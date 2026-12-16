from __future__ import annotations

from blessed import Terminal

StyleRun = tuple[int, int, str]
Row = tuple[str, tuple[StyleRun, ...], str | None]
MAX_INLINE_ANSI_SEQUENCES = 8


def _consume_escape(text: str, start: int) -> tuple[str, int] | None:
    """Consumes one ANSI CSI or ESC sequence without exposing it as a cell"""
    if start + 1 >= len(text) or text[start] != "\x1b":
        return None

    if text[start + 1] == "[":
        index = start + 2
        while index < len(text):
            codepoint = ord(text[index])
            if 0x40 <= codepoint <= 0x7E:
                return text[start : index + 1], index + 1
            index += 1
        return None

    # ESC sequences such as xterm's charset reset ESC ( B
    index = start + 1
    while index < len(text) and 0x20 <= ord(text[index]) <= 0x2F:
        index += 1

    if index < len(text) and 0x30 <= ord(text[index]) <= 0x7E:
        return text[start : index + 1], index + 1

    return None


def _apply_sgr(sequence: str) -> str:
    """Tracks the foreground style emitted by the current frame renderer"""
    parameters = sequence[2:-1]
    values = parameters.split(";") if parameters else ["0"]

    if values == ["0"] or values == ["39"]:
        return ""

    return sequence


def _parse_ansi_row(line: str, style: str) -> tuple[Row, str]:
    """Parses one row, using raw ANSI for rows with many color transitions"""
    if line.count("\x1b") > MAX_INLINE_ANSI_SEQUENCES:
        return ("", (), line), ""

    characters: list[str] = []
    style_runs: list[StyleRun] = []
    row_length = 0
    index = 0

    while index < len(line):
        escape_index = line.find("\x1b", index)
        boundary = escape_index if escape_index >= 0 else len(line)

        if boundary > index:
            segment = line[index:boundary]
            segment_end = row_length + len(segment)
            characters.append(segment)

            if style:
                if (
                    style_runs
                    and style_runs[-1][1] == row_length
                    and style_runs[-1][2] == style
                ):
                    run_start, _, run_style = style_runs[-1]
                    style_runs[-1] = (run_start, segment_end, run_style)
                else:
                    style_runs.append((row_length, segment_end, style))

            row_length = segment_end
            index = boundary
            if index >= len(line):
                break

        parsed = _consume_escape(line, index)
        if parsed is not None:
            sequence, index = parsed
            if sequence.startswith("\x1b[") and sequence.endswith("m"):
                style = _apply_sgr(sequence)
        else:
            index += 1

    return ("".join(characters), tuple(style_runs), None), style


def _parse_ansi_frame(frame: str, width: int, height: int) -> list[Row]:
    """Parses ANSI output row-by-row into fixed-width terminal rows"""
    rows: list[Row] = []
    style = ""

    for line in frame.split("\n")[:height]:
        line = line.replace("\r", "")
        row, style = _parse_ansi_row(line, style)
        text, runs, raw = row

        if raw is None:
            if len(text) < width:
                text += " " * (width - len(text))
            elif len(text) > width:
                text = text[:width]

            runs = tuple(
                (start, min(end, width), run_style)
                for start, end, run_style in runs
                if start < width and start < min(end, width)
            )

        rows.append((text, runs, raw))

    while len(rows) < height:
        rows.append((" " * width, (), None))

    return rows


def _expand_styles(runs: tuple[StyleRun, ...], width: int) -> list[str]:
    styles = [""] * width
    for start, end, style in runs:
        styles[start:end] = [style] * (end - start)
    return styles


def _changed_spans(
    previous: Row,
    current: Row,
    merge_gap: int,
    width: int,
) -> tuple[list[tuple[int, int]], list[str] | None]:
    """Returns changed spans and current styles, if a row needs cell-level diff"""
    previous_text, previous_runs, previous_raw = previous
    current_text, current_runs, current_raw = current

    if previous_raw is not None or current_raw is not None:
        if previous_raw == current_raw:
            return [], None
        return [(0, width)], None

    if previous_text == current_text and previous_runs == current_runs:
        return [], None

    current_styles = None
    if previous_runs or current_runs:
        previous_styles = _expand_styles(previous_runs, len(previous_text))
        current_styles = _expand_styles(current_runs, len(current_text))
    else:
        previous_styles = None

    changed: list[int] = []
    for index, char in enumerate(current_text):
        if char != previous_text[index] or (
            current_styles is not None
            and current_styles[index] != previous_styles[index]
        ):
            changed.append(index)

    if not changed:
        return [], current_styles

    spans: list[tuple[int, int]] = []
    start = last = changed[0]
    for index in changed[1:]:
        if index - last - 1 <= merge_gap:
            last = index
            continue

        spans.append((start, last + 1))
        start = last = index

    spans.append((start, last + 1))
    return spans, current_styles


class DifferentialRenderer:
    """Emit only changed terminal cells from a previously rendered frame"""

    def __init__(self, merge_gap: int = 2) -> None:
        if merge_gap < 0:
            raise ValueError("merge_gap must be non-negative")

        self.merge_gap = merge_gap
        self._previous: list[Row] | None = None
        self._dimensions: tuple[int, int] | None = None

    def reset(self) -> None:
        """Forget the previous frame, forcing the next frame to repaint"""
        self._previous = None
        self._dimensions = None

    def render(self, frame: str, term: Terminal) -> str:
        """Return cursor-positioned ANSI output for the changed frame cells"""
        width = max(0, int(term.width))
        height = max(0, int(term.height))
        dimensions = (width, height)
        current = _parse_ansi_frame(frame, width, height)

        geometry_changed = self._dimensions != dimensions
        full_repaint = self._previous is None or geometry_changed
        normal = str(term.normal)

        if full_repaint:
            self._previous = current
            self._dimensions = dimensions
            return "".join((normal, str(term.clear), str(term.move_xy(0, 0)), frame))

        output: list[str] = []
        previous = self._previous

        for y, row in enumerate(current):
            spans, current_styles = _changed_spans(
                previous[y], row, self.merge_gap, width
            )
            if not spans:
                continue

            raw = row[2]
            if raw is not None:
                output.extend((str(term.move_xy(0, y)), raw, normal))
                continue

            current_text = row[0]
            for start, end in spans:
                output.append(str(term.move_xy(start, y)))
                active_style: str | None = None

                for index in range(start, end):
                    style = current_styles[index] if current_styles is not None else ""
                    if style != active_style:
                        if style:
                            output.append(style)
                        elif active_style:
                            output.append(normal)
                        active_style = style

                    output.append(current_text[index])

                if active_style:
                    output.append(normal)

        self._previous = current
        self._dimensions = dimensions
        return "".join(output)
