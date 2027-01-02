from collections.abc import Callable
from dataclasses import dataclass
import html
import re

_ATTR_RE = re.compile(
    r"""([A-Za-z0-9_.-]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+)))?"""
)
_EL_RE = re.compile(
    r"^!(?:el|element)\s+([A-Za-z0-9_-]+)\s+'([^']*)'?(?:\s+att='([^']*)')?",
    re.IGNORECASE,
)
_EN_RE = re.compile(
    r"^!(?:en|entity)\s+([A-Za-z0-9_-]+)\s+(.*)$",
    re.IGNORECASE,
)

_POS_TOKEN_RE = re.compile(
    r"""([A-Za-z0-9_.-]+)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))|"([^"]*)"|'([^']*)'|([^\s>]+)"""
)

_EXIT_TYPES: dict[str, str] = {
    "X": "walk",
    "XX": "walk",
    "W": "swim",
    "WW": "swim",
    "L": "launch",
    "LL": "launch",
    "Y": "land",
    "YY": "land",
}

_KNOWN_MXP_TAGS: frozenset[str] = frozenset({
    "A",
    "B",
    "I",
    "U",
    "S",
    "H",
    "P",
    "BR",
    "NOBR",
    "C",
    "COLOR",
    "FONT",
    "SEND",
    "EXPIRE",
    "GAUGE",
    "STAT",
    "VAR",
    "VERSION",
    "SUPPORT",
    "Z",
    *_EXIT_TYPES.keys(),
})

_ANSI_STRIP_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")


@dataclass
class MxpLink:
    start: int
    end: int
    href: str
    hint: str = ""
    prompt: bool = False
    is_url: bool = False


@dataclass
class MxpEvent:
    kind: str  # "color", "send_start", "send_end", "expire", "define", "entity", "gauge", "tag"
    tag: str
    attrs: dict[str, str]


def _extract_positional(attr_str: str) -> list[str]:
    values: list[str] = []
    for m in _POS_TOKEN_RE.finditer(attr_str):
        if m.group(1) is None:
            raw = (
                m.group(5)
                if m.group(5) is not None
                else (m.group(6) if m.group(6) is not None else (m.group(7) or ""))
            )
            values.append(html.unescape(raw))
    return values


def _find_tag_end(data: str, start: int) -> int:
    """Return index of the closing '>' outside single/double quotes, or -1."""
    quote: str | None = None
    i = start
    n = len(data)
    while i < n:
        ch = data[i]
        if quote is not None:
            if ch == quote:
                quote = None
        elif ch in ('"', "'"):
            quote = ch
        elif ch == ">":
            return i
        i += 1
    return -1
def _unescape_preserving_links(
    raw: str, links: list[MxpLink]
) -> tuple[str, list[MxpLink]]:
    if not links:
        return html.unescape(raw), []
    plain_parts: list[str] = []
    vis_map: dict[int, int] = {0: 0}
    vis_in = 0
    vis_out = 0
    link_points = {0, *(lk.start for lk in links), *(lk.end for lk in links)}

    i = 0
    n = len(raw)
    buf: list[str] = []

    def _flush_buf():
        nonlocal vis_out
        if buf:
            unescaped = html.unescape("".join(buf))
            plain_parts.append(unescaped)
            vis_out += len(unescaped)
            buf.clear()

    while i < n:
        if vis_in in link_points:
            _flush_buf()
            vis_map[vis_in] = vis_out
        if raw[i] == "\x1b" and i + 1 < n and raw[i + 1] == "[":
            m = _ANSI_STRIP_RE.match(raw, i)
            if m:
                _flush_buf()
                plain_parts.append(m.group(0))
                i = m.end()
                continue
        buf.append(raw[i])
        vis_in += 1
        i += 1

    _flush_buf()
    vis_map[vis_in] = vis_out

    adjusted = [
        MxpLink(
            start=vis_map[lk.start],
            end=vis_map[lk.end],
            href=lk.href,
            hint=lk.hint,
            prompt=lk.prompt,
            is_url=lk.is_url,
        )
        for lk in links
        if vis_map.get(lk.end, 0) > vis_map.get(lk.start, 0)
    ]
    return "".join(plain_parts), adjusted


class MxpParser:
    def __init__(self, send_raw: Callable[[bytes], None]):
        self.send_raw = send_raw
        self._active_link: dict[str, object] | None = None
        self._buf = ""
        self._mode = 0  # 0=open, 1=secure, 2=locked
        self._default_mode = 0
        self._temp_secure = False
        self._in_room_short = False
        self._room_short_parts: list[str] = []
        self.room_short: str = ""
        self.room_exits: list[tuple[str, str]] = []  # (direction, exit_type)
        self.elements: dict[str, tuple[str, list[str]]] = {}
        self.entities: dict[str, str] = {}
        self.gauges: dict[str, dict[str, str]] = {}

    def _is_known_tag_prefix(self, snippet: str) -> bool | None:
        """
        Return True if snippet (starting at '<') begins a known MXP or defined element tag,
        False if it is plain text, or None if more bytes are needed across a packet split.
        """
        j = 1
        if j < len(snippet) and snippet[j] == "/":
            j += 1
        if j >= len(snippet):
            return None
        if snippet[j] == "!":
            return True
        end_name = j
        while end_name < len(snippet) and (
            snippet[end_name].isalnum() or snippet[end_name] in "_-"
        ):
            end_name += 1
        if end_name == j:
            return False
        if end_name == len(snippet):
            return None
        name = snippet[j:end_name].upper()
        return name in _KNOWN_MXP_TAGS or name in self.elements
    def feed(self, text: str) -> tuple[str, list[MxpEvent]]:
        plain, events, _links = self.feed_with_links(text)
        return plain, events

    def feed_with_links(
        self, text: str
    ) -> tuple[str, list[MxpEvent], list[MxpLink]]:
        data = self._buf + text
        self._buf = ""
        out: list[str] = []
        out_len = 0
        events: list[MxpEvent] = []
        links: list[MxpLink] = []
        i = 0
        n = len(data)

        def _flush_link():
            if self._active_link is None:
                return
            info = self._active_link
            self._active_link = None
            start = int(info["start"])
            if out_len <= start:
                return
            raw_text = _ANSI_STRIP_RE.sub(
                "", html.unescape("".join(out[int(info["out_idx"]) :]))
            )
            href = str(info["href"] or raw_text).replace("&text;", raw_text).strip()
            hint = str(info["hint"] or "").replace("&text;", raw_text).strip()
            if not href:
                return
            links.append(
                MxpLink(
                    start=start,
                    end=out_len,
                    href=href,
                    hint=hint,
                    prompt=bool(info["prompt"]),
                    is_url=bool(info["is_url"]),
                )
            )

        while i < n:
            ch = data[i]
            if ch == "\x1b" and i + 1 < n and data[i + 1] == "[":
                end = i + 2
                while end < n and not ("@" <= data[end] <= "~"):
                    end += 1
                if end >= n:
                    self._buf = data[i:]
                    break
                if data[end] == "z" and data[i + 2 : end].isdigit():
                    self._apply_mode(int(data[i + 2 : end]))
                else:
                    out.append(data[i : end + 1])
                i = end + 1
                continue

            if ch == "\n":
                _flush_link()
                if self._in_room_short:
                    self._in_room_short = False
                    self.room_short = html.unescape(
                        "".join(self._room_short_parts)
                    ).strip()
                    self._room_short_parts = []
                    if self.room_short:
                        events.append(
                            MxpEvent(
                                kind="room_short",
                                tag="Z",
                                attrs={"text": self.room_short},
                            )
                        )
                if self._temp_secure:
                    self._temp_secure = False
                self._mode = self._default_mode
                out.append(ch)
                out_len += 1
                i += 1
                continue

            if ch == "<":
                known = self._is_known_tag_prefix(data[i : i + 32])
                if known is None:
                    self._buf = data[i:]
                    break
                if self._mode in (0, 1) or known:
                    close = _find_tag_end(data, i + 1)
                    if close == -1:
                        if len(data) - i > 512:
                            out.append(ch)
                            out_len += 1
                            i += 1
                            continue
                        self._buf = data[i:]
                        break

                    raw_tag = data[i + 1 : close].strip()
                    if self._temp_secure:
                        self._temp_secure = False
                        self._mode = self._default_mode
                    ev = self._handle_tag(raw_tag)
                    if ev is not None:
                        events.append(ev)
                        if ev.kind == "send_start":
                            _flush_link()
                            is_url = ev.tag == "A"
                            self._active_link = {
                                "start": out_len,
                                "out_idx": len(out),
                                "href": ev.attrs.get("HREF", ""),
                                "hint": ev.attrs.get("HINT", ""),
                                "prompt": "PROMPT" in ev.attrs,
                                "is_url": is_url,
                            }
                        elif ev.kind in ("send_end", "room_short"):
                            _flush_link()
                    i = close + 1
                    if raw_tag.lower().startswith(("!el ", "!element ")):
                        tail = re.match(r"'\s*(?:att='[^']*'\s*)?>", data[i:])
                        if tail:
                            i += tail.end()
                    continue

            out.append(ch)
            out_len += 1
            if self._in_room_short:
                self._room_short_parts.append(ch)
            i += 1

        _flush_link()
        raw_joined = "".join(out)
        if self._mode in (0, 1) and "&" in raw_joined:
            plain, links = _unescape_preserving_links(raw_joined, links)
        else:
            plain = html.unescape(raw_joined) if self._mode in (0, 1) else raw_joined
        return plain, events, links

    def _apply_mode(self, code: int):
        if code in (0, 1, 2):
            self._mode = code
            self._temp_secure = False
        elif code == 3:
            self._default_mode = 0
            self._mode = 0
            self._temp_secure = False
        elif code == 4:
            self._mode = 1
            self._temp_secure = True
        elif code == 5:
            self._default_mode = 0
            self._mode = 0
        elif code == 6:
            self._default_mode = 1
            self._mode = 1
        elif code == 7:
            self._default_mode = 2
            self._mode = 2

    def _handle_tag(self, raw_tag: str) -> MxpEvent | None:
        if not raw_tag:
            return None

        if raw_tag.startswith("!"):
            el_match = _EL_RE.match(raw_tag)
            if el_match:
                el_name = el_match.group(1).upper()
                template = el_match.group(2)
                att_names = (
                    el_match.group(3).split() if el_match.group(3) else []
                )
                self.elements[el_name] = (template, att_names)
                return MxpEvent(
                    kind="define",
                    tag=el_name,
                    attrs={"template": template, "att": " ".join(att_names)},
                )
            en_match = _EN_RE.match(raw_tag)
            if en_match:
                key = en_match.group(1).lower()
                val = html.unescape(en_match.group(2).strip().strip("'\""))
                self.entities[key] = val
                return MxpEvent(kind="entity", tag=key, attrs={"value": val})
            return MxpEvent(kind="define", tag=raw_tag, attrs={})

        closing = raw_tag.startswith("/")
        body = raw_tag[1:].strip() if closing else raw_tag
        parts = body.split(None, 1)
        tag = parts[0].upper()
        attr_str = parts[1] if len(parts) > 1 else ""
        attrs: dict[str, str] = {}
        for m in _ATTR_RE.finditer(attr_str):
            val = (
                m.group(2)
                if m.group(2) is not None
                else (m.group(3) if m.group(3) is not None else (m.group(4) or ""))
            )
            attrs[m.group(1).upper()] = html.unescape(val)
        if tag == "VERSION" and not closing:
            reply = "\x1b[1z<VERSION MXP=1.0 CLIENT=Istari VERSION=0.1 REGISTERED=no>\r\n"
            self.send_raw(reply.encode("utf-8"))
            return None

        if tag == "SUPPORT" and not closing:
            supported = {
                "A",
                "SEND",
                "EXPIRE",
                "GAUGE",
                "STAT",
                "VAR",
                "COLOR",
                "FONT",
                "FONT.FACE",
                "FONT.SIZE",
                "FONT.COLOR",
                "FONT.BACK",
                "U",
                "B",
                "I",
                "S",
                "H",
                "BR",
                "P",
                "NOBR",
            }
            raw_tokens = [tok.lstrip("+-?") for tok in attr_str.split()]
            if raw_tokens:
                flags = " ".join(
                    f"+{tok}" if tok.upper() in supported else f"-{tok}"
                    for tok in raw_tokens
                )
            else:
                flags = " ".join(f"+{name.lower()}" for name in sorted(supported))
            reply = f"\x1b[1z<SUPPORTS {flags}>\r\n"
            self.send_raw(reply.encode("utf-8"))
            return None

        if tag == "GAUGE" and not closing:
            pos = [
                m.group(1).lower()
                for m in _ATTR_RE.finditer(attr_str)
                if m.group(2) is None and m.group(3) is None and m.group(4) is None
            ]
            if len(pos) >= 2:
                info = {
                    "value_entity": pos[0],
                    "max_entity": pos[1],
                    "caption": attrs.get("CAPTION", pos[0].upper()),
                    "color": attrs.get("COLOR", ""),
                }
                self.gauges[pos[0]] = info
                return MxpEvent(kind="gauge", tag=pos[0], attrs=info)

        if tag == "EXPIRE" and not closing:
            self.room_exits = []
            return MxpEvent(kind="expire", tag=tag, attrs=attrs)

        if tag == "Z":
            if not closing:
                self._in_room_short = True
                self._room_short_parts = []
                self.room_short = ""
                self.room_exits = []
                return MxpEvent(
                    kind="send_start",
                    tag=tag,
                    attrs={"HREF": "l", "HINT": "look", "EXPIRE": "room_exits"},
                )
            if self._in_room_short:
                self._in_room_short = False
                self.room_short = html.unescape("".join(self._room_short_parts)).strip()
                self._room_short_parts = []
            if self.room_short:
                return MxpEvent(
                    kind="room_short",
                    tag=tag,
                    attrs={"text": self.room_short},
                )
            return None

        if tag in _EXIT_TYPES:
            if closing:
                return MxpEvent(kind="send_end", tag=tag, attrs={})
            if self._in_room_short:
                self._in_room_short = False
                self.room_short = (
                    html.unescape("".join(self._room_short_parts))
                    .rstrip(" (")
                    .strip()
                )
                self._room_short_parts = []
            pos_vals = _extract_positional(attr_str)
            if pos_vals and pos_vals[0].strip():
                exit_dir = pos_vals[0].strip().lower()
                exit_type = _EXIT_TYPES[tag]
                entry = (exit_dir, exit_type)
                if entry not in self.room_exits:
                    self.room_exits.append(entry)
                if tag in self.elements:
                    template, att_names = self.elements[tag]
                    resolved = template
                    for name, val in zip(att_names, pos_vals):
                        resolved = resolved.replace(f"&{name};", val)
                    send_match = re.search(r"<send\b([^>]*)>", resolved, re.IGNORECASE)
                    if send_match:
                        send_attrs: dict[str, str] = {"EXIT_TYPE": exit_type}
                        for m in _ATTR_RE.finditer(send_match.group(1)):
                            val = (
                                m.group(2)
                                if m.group(2) is not None
                                else (
                                    m.group(3)
                                    if m.group(3) is not None
                                    else (m.group(4) or "")
                                )
                            )
                            send_attrs[m.group(1).upper()] = html.unescape(val)
                        return MxpEvent(kind="send_start", tag=tag, attrs=send_attrs)

        if tag in self.elements:
            if closing:
                return MxpEvent(kind="send_end", tag=tag, attrs={})
            template, att_names = self.elements[tag]
            pos_vals = _extract_positional(attr_str)
            resolved = template
            for name, val in zip(att_names, pos_vals):
                resolved = resolved.replace(f"&{name};", val)
            send_match = re.search(r"<send\b([^>]*)>", resolved, re.IGNORECASE)
            if send_match:
                send_attrs: dict[str, str] = {}
                for m in _ATTR_RE.finditer(send_match.group(1)):
                    val = (
                        m.group(2)
                        if m.group(2) is not None
                        else (m.group(3) if m.group(3) is not None else (m.group(4) or ""))
                    )
                    send_attrs[m.group(1).upper()] = html.unescape(val)
                return MxpEvent(kind="send_start", tag=tag, attrs=send_attrs)

        if tag in ("SEND", "A"):
            return MxpEvent(
                kind="send_end" if closing else "send_start", tag=tag, attrs=attrs
            )
        if tag in ("COLOR", "C"):
            return MxpEvent(kind="color", tag="SLASH" if closing else tag, attrs=attrs)
        if tag == "EXPIRE":
            return MxpEvent(kind="expire", tag=tag, attrs=attrs)
        return MxpEvent(kind="tag", tag=f"/{tag}" if closing else tag, attrs=attrs)
