import curses
import os
import re
import select
import shlex
import subprocess
import sys
import tempfile
import termios
from pathlib import Path


COMMON_IMPORTS = {
    "JOptionPane": "javax.swing.JOptionPane",
    "JFrame": "javax.swing.JFrame",
    "JButton": "javax.swing.JButton",
    "JTextField": "javax.swing.JTextField",
    "JLabel": "javax.swing.JLabel",
    "Scanner": "java.util.Scanner",
    "ArrayList": "java.util.ArrayList",
    "LinkedList": "java.util.LinkedList",
    "List": "java.util.List",
    "Map": "java.util.Map",
    "HashMap": "java.util.HashMap",
    "HashSet": "java.util.HashSet",
    "Set": "java.util.Set",
    "Arrays": "java.util.Arrays",
    "Collections": "java.util.Collections",
    "Random": "java.util.Random",
    "LocalDate": "java.time.LocalDate",
    "LocalTime": "java.time.LocalTime",
    "LocalDateTime": "java.time.LocalDateTime",
    "DateTimeFormatter": "java.time.format.DateTimeFormatter",
    "BigDecimal": "java.math.BigDecimal",
    "BigInteger": "java.math.BigInteger",
    "Files": "java.nio.file.Files",
    "Path": "java.nio.file.Path",
    "Paths": "java.nio.file.Paths",
    "IOException": "java.io.IOException",
}

JAVA_METHODS = [
    "println()", "print()", "printf()", "nextLine()", "nextInt()", "nextDouble()",
    "next()", "hasNext()", "hasNextInt()", "add()", "remove()", "get()", "set()",
    "size()", "isEmpty()", "clear()", "contains()", "put()", "keySet()", "values()",
    "length()", "charAt()", "substring()", "toLowerCase()", "toUpperCase()", "trim()",
    "equals()", "split()", "replace()", "indexOf()", "startsWith()", "endsWith()",
    "showMessageDialog()", "showInputDialog()", "showConfirmDialog()", "parseInt()",
    "parseDouble()", "valueOf()", "abs()", "max()", "min()", "pow()", "sqrt()", "random()",
]


def build_suggestions_catalog():
    items = []
    seen = set()

    def add_item(key, completion, import_stmt=None):
        entry = (key.lower(), completion, import_stmt)
        if entry not in seen:
            seen.add(entry)
            items.append((key, completion, import_stmt))

    snippets = {
        "pub": ("public", None),
        "pri": ("private", None),
        "pro": ("protected", None),
        "sta": ("static", None),
        "voi": ("void", None),
        "cla": ("class", None),
        "str": ("String", None),
        "ret": ("return", None),
        "sout": ("System.out.println();", None),
        "sys": ("System.out.println();", None),
        "psvm": ("public static void main(String[] args) {\n    \n}", None),
        "main": ("public static void main(String[] args) {\n    \n}", None),
        "fori": ("for (int i = 0; i < n; i++) {\n    \n}", None),
        "fore": ("for (var item : lista) {\n    \n}", None),
        "whi": ("while (condicion) {\n    \n}", None),
        "ife": ("if (condicion) {\n    \n} else {\n    \n}", None),
        "swi": ("switch (opcion) {\n    case 1:\n        break;\n    default:\n        break;\n}", None),
        "scan": ("Scanner sc = new Scanner(System.in);", "java.util.Scanner"),
        "jopmsg": ("JOptionPane.showMessageDialog(null, \"Mensaje\");", "javax.swing.JOptionPane"),
        "jopin": ("String dato = JOptionPane.showInputDialog(\"Ingresa un valor:\");", "javax.swing.JOptionPane"),
    }
    for k, (comp, imp) in snippets.items():
        add_item(k, comp, imp)

    keywords = (
        "abstract assert break case catch class const continue default do else enum "
        "extends final finally for goto if implements import instanceof interface native "
        "new package private protected public return static strictfp super switch "
        "synchronized this throw throws transient try volatile while var record sealed "
        "permits non-sealed"
    ).split()
    for kw in keywords:
        add_item(kw, kw, None)

    for cls_name, pkg in COMMON_IMPORTS.items():
        add_item(cls_name, cls_name, pkg)

    base_classes = list(COMMON_IMPORTS.keys()) + [
        "String", "Object", "Integer", "Double", "Float", "Boolean", "Character",
        "Long", "Short", "Byte", "System", "Math", "Exception", "RuntimeException",
        "StringBuilder", "Thread", "Runnable", "Optional", "Stream", "Collectors",
        "File", "FileReader", "FileWriter", "BufferedReader", "PrintWriter",
    ]
    for c in base_classes:
        add_item(c, c, COMMON_IMPORTS.get(c))
        for m in JAVA_METHODS:
            m_clean = m.rstrip("()")
            add_item(f"{c}.{m_clean}", f"{c}.{m}", COMMON_IMPORTS.get(c))

    prefixes = [
        "get", "set", "is", "has", "find", "create", "build", "calc",
        "print", "read", "save", "load", "update", "delete", "check", "validate",
    ]
    subjects = [
        "Dato", "Datos", "Valor", "Total", "Promedio", "Nombre", "Edad", "Lista",
        "Item", "Usuario", "Producto", "Resultado", "Contador", "Archivo", "Entrada", "Salida",
    ]
    for p in prefixes:
        for s in subjects:
            name = f"{p}{s}()"
            add_item(name, name, None)

    for idx in range(1, 301):
        add_item(f"variable{idx}", f"int variable{idx} = 0;", None)
        add_item(f"metodo{idx}", f"public void metodo{idx}() {{\n    \n}}", None)

    return items


SUGGESTIONS_CATALOG = build_suggestions_catalog()


class JavaEditor:
    INDENT = "    "
    PAIRS = {"{": "}", "(": ")", "[": "]", '"': '"', "'": "'"}
    MAX_HISTORY = 500
    SETTINGS_PATH = Path.home() / ".config" / "terminal-programming" / "palette"

    def __init__(self, stdscr):
        self.stdscr = stdscr
        self.palette_options = ["Clásica", "Océano", "Bosque", "Atardecer", "Monocromática"]
        self.palette_name = self.load_palette_setting()
        self.palette_menu_open = False
        self.palette_index = self.palette_options.index(self.palette_name)
        self.init_syntax_colors()

        self.lines = [""]
        self.cursor_y = 0
        self.cursor_x = 0
        self.scroll_y = 0
        self.scroll_x = 0
        self.filepath = None
        self.status = "Ctrl+P o Alt+Shift+M: /comandos | Ctrl+Espacio: sugerencias | Alt+Shift+F: acomodar"

        self.console_visible = True
        self.console_lines = [
            "Terminal Programming",
            "Consola preparada.",
            "Ctrl+R para ejecutar Java.",
        ]
        self.console_input = ""
        self.console_active = False
        self.java_process = None
        self.java_temp = None

        self.suggestions = []
        self.suggestion_index = 0
        self.suggestion_start = 0
        self.suggestion_end = 0

        self.undo_stack = []
        self.redo_stack = []
        self.search_term = ""

        self.command_palette_open = False
        self.command_input = ""
        self.command_index = 0
        self.command_items = [
            ("/paletas de colores", "Elegir los colores del editor"),
            ("/temas", "Opciones de apariencia"),
            ("/negritas", "Configurar texto en negrita"),
            ("/consola", "Mostrar u ocultar la consola"),
            ("/configuracion", "Abrir configuración"),
            ("/ayuda", "Mostrar ayuda de comandos"),
        ]

        self.diagnostics_by_line = {}
        self.last_diagnostic_summary = ""
        self.last_error_line = None
        self.recompute_diagnostics()

        if len(sys.argv) > 1:
            path = Path(sys.argv[1]).expanduser().resolve()
            if path.is_file():
                self.filepath = path
                try:
                    self.lines = path.read_text(encoding="utf-8").splitlines() or [""]
                    self.recompute_diagnostics()
                except OSError as error:
                    self.status = f"No se pudo abrir: {error}"

    # -------------------- HISTORIAL --------------------
    def snapshot(self):
        return (self.lines.copy(), self.cursor_y, self.cursor_x)

    def record_undo(self):
        self.undo_stack.append(self.snapshot())
        if len(self.undo_stack) > self.MAX_HISTORY:
            self.undo_stack.pop(0)
        self.redo_stack.clear()

    def undo(self):
        if not self.undo_stack:
            self.status = "Nada que deshacer"
            return
        self.redo_stack.append(self.snapshot())
        self.lines, self.cursor_y, self.cursor_x = self.undo_stack.pop()
        self.close_suggestions()
        self.recompute_diagnostics()
        self.status = "Cambio deshecho"

    def redo(self):
        if not self.redo_stack:
            self.status = "Nada que rehacer"
            return
        self.undo_stack.append(self.snapshot())
        self.lines, self.cursor_y, self.cursor_x = self.redo_stack.pop()
        self.close_suggestions()
        self.recompute_diagnostics()
        self.status = "Cambio rehecho"

    # -------------------- AVISOS EN TIEMPO REAL --------------------
    def recompute_diagnostics(self):
        diag_by_line = {}

        def add_diag(line_idx, msg):
            diag_by_line.setdefault(line_idx, [])
            if msg not in diag_by_line[line_idx]:
                diag_by_line[line_idx].append(msg)

        brace_depth = 0
        paren_depth = 0
        bracket_depth = 0

        type_words = (
            "int|double|float|long|short|byte|boolean|char|String|"
            "Scanner|ArrayList|LinkedList|HashMap|HashSet|var"
        )
        decl_pattern = re.compile(rf"\b(?:{type_words})\s+([A-Za-z_]\w*)\s*(?:=|;)")

        declarations = []
        all_identifiers_by_line = {}

        for idx, raw_line in enumerate(self.lines):
            stripped = raw_line.strip()
            code_no_str = re.sub(r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'', "", raw_line)
            code_clean = re.sub(r"//.*", "", code_no_str)

            for m in decl_pattern.finditer(code_clean):
                declarations.append((idx, m.group(1)))

            ids = re.findall(r"\b([A-Za-z_]\w*)\b", code_clean)
            all_identifiers_by_line[idx] = ids

            brace_depth += code_clean.count("{") - code_clean.count("}")
            paren_depth += code_clean.count("(") - code_clean.count(")")
            bracket_depth += code_clean.count("[") - code_clean.count("]")

            if brace_depth < 0:
                add_diag(idx, "Llave '}' sobrante")
                brace_depth = 0
            if paren_depth < 0:
                add_diag(idx, "Paréntesis ')' sobrante")
                paren_depth = 0
            if bracket_depth < 0:
                add_diag(idx, "Corchete ']' sobrante")
                bracket_depth = 0

            if (
                stripped
                and not stripped.startswith(("//", "/*", "*", "package ", "import ", "@"))
                and not stripped.endswith((";", "{", "}", ":", ","))
                and not re.match(r"^(if|else|for|while|switch|try|catch|finally|class|interface|enum)\b", stripped)
                and ("=" in code_clean or re.match(r"^(System\.out\.print|return|break|continue|throw)\b", stripped))
            ):
                add_diag(idx, "Posible falta de ';'")

        if brace_depth > 0:
            add_diag(len(self.lines) - 1, f"Faltan {brace_depth} llave(s) '}}' por cerrar")
        if paren_depth > 0:
            add_diag(len(self.lines) - 1, f"Faltan {paren_depth} paréntesis ')' por cerrar")
        if bracket_depth > 0:
            add_diag(len(self.lines) - 1, f"Faltan {bracket_depth} corchete(s) ']' por cerrar")

        for decl_line, var_name in declarations:
            used_later = False
            for later_line in range(decl_line + 1, len(self.lines)):
                if var_name in all_identifiers_by_line.get(later_line, []):
                    used_later = True
                    break
            occurrences_same_line = all_identifiers_by_line.get(decl_line, []).count(var_name)
            if not used_later and occurrences_same_line <= 1:
                add_diag(decl_line, f"Variable '{var_name}' sin usar")

        self.diagnostics_by_line = diag_by_line
        total_warnings = sum(len(v) for v in diag_by_line.values())
        if total_warnings == 0:
            self.last_diagnostic_summary = ""
        else:
            first_line = sorted(diag_by_line.keys())[0]
            first_msg = diag_by_line[first_line][0]
            self.last_diagnostic_summary = f"Aviso L{first_line + 1}: {first_msg} ({total_warnings})"

    # -------------------- FORMATO / AUTOACOMODO --------------------
    def auto_format_code(self):
        self.record_undo()
        formatted = []
        indent_level = 0
        for raw in self.lines:
            line = raw.strip()
            if not line:
                formatted.append("")
                continue
            if line.startswith(("}", ")", "]")):
                indent_level = max(0, indent_level - 1)
            current_indent = "    " * indent_level
            formatted.append(current_indent + line)

            opens = line.count("{") - line.count("}")
            if opens > 0:
                indent_level += opens
            elif opens < 0:
                indent_level = max(0, indent_level + opens)

        self.lines = formatted or [""]
        self.cursor_y = min(self.cursor_y, len(self.lines) - 1)
        self.cursor_x = min(self.cursor_x, len(self.lines[self.cursor_y]))
        self.recompute_diagnostics()
        self.status = "Código autoacomodado (Alt+Shift+F)"

    # -------------------- IMPORTS AUTOMÁTICOS --------------------
    def ensure_import(self, import_pkg):
        if not import_pkg:
            return False
        import_line = f"import {import_pkg};"
        if any(import_line in line for line in self.lines):
            return False

        insert_at = 0
        for idx, line in enumerate(self.lines):
            s = line.strip()
            if s.startswith("package ") or s.startswith("import "):
                insert_at = idx + 1
            elif s and not s.startswith(("//", "/*", "*")):
                break

        self.lines.insert(insert_at, import_line)
        if self.cursor_y >= insert_at:
            self.cursor_y += 1
        return True

    # -------------------- COLORES Y SINTAXIS --------------------
    def init_syntax_colors(self):
        self.syntax_colors = {}
        self.syntax_enabled = False
        try:
            if not curses.has_colors():
                return
            curses.start_color()
            try:
                curses.use_default_colors()
                background = -1
            except curses.error:
                background = curses.COLOR_BLACK

            palettes = {
                "Clásica": {
                    "keyword": curses.COLOR_BLUE,
                    "type": curses.COLOR_CYAN,
                    "string": curses.COLOR_GREEN,
                    "comment": curses.COLOR_WHITE,
                    "number": curses.COLOR_YELLOW,
                    "method": curses.COLOR_MAGENTA,
                    "class": curses.COLOR_CYAN,
                },
                "Océano": {
                    "keyword": curses.COLOR_CYAN,
                    "type": curses.COLOR_BLUE,
                    "string": curses.COLOR_GREEN,
                    "comment": curses.COLOR_WHITE,
                    "number": curses.COLOR_YELLOW,
                    "method": curses.COLOR_MAGENTA,
                    "class": curses.COLOR_CYAN,
                },
                "Bosque": {
                    "keyword": curses.COLOR_GREEN,
                    "type": curses.COLOR_CYAN,
                    "string": curses.COLOR_YELLOW,
                    "comment": curses.COLOR_WHITE,
                    "number": curses.COLOR_BLUE,
                    "method": curses.COLOR_MAGENTA,
                    "class": curses.COLOR_GREEN,
                },
                "Atardecer": {
                    "keyword": curses.COLOR_MAGENTA,
                    "type": curses.COLOR_YELLOW,
                    "string": curses.COLOR_RED,
                    "comment": curses.COLOR_WHITE,
                    "number": curses.COLOR_CYAN,
                    "method": curses.COLOR_BLUE,
                    "class": curses.COLOR_MAGENTA,
                },
                "Monocromática": {
                    "keyword": curses.COLOR_WHITE,
                    "type": curses.COLOR_CYAN,
                    "string": curses.COLOR_WHITE,
                    "comment": curses.COLOR_WHITE,
                    "number": curses.COLOR_CYAN,
                    "method": curses.COLOR_WHITE,
                    "class": curses.COLOR_CYAN,
                },
            }
            palette = palettes.get(self.palette_name, palettes["Clásica"])
            for index, name in enumerate(
                ("keyword", "type", "string", "comment", "number", "method", "class"),
                start=1,
            ):
                curses.init_pair(index, palette[name], background)
                self.syntax_colors[name] = curses.color_pair(index)
            self.syntax_enabled = True
        except curses.error:
            self.syntax_colors = {}
            self.syntax_enabled = False

    def load_palette_setting(self):
        try:
            saved = self.SETTINGS_PATH.read_text(encoding="utf-8").strip()
            if saved in self.palette_options:
                return saved
        except OSError:
            pass
        return "Clásica"

    def save_palette_setting(self):
        try:
            self.SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
            self.SETTINGS_PATH.write_text(self.palette_name + "\n", encoding="utf-8")
            return True
        except OSError:
            return False

    def open_palette_menu(self):
        self.palette_menu_open = True
        self.palette_index = self.palette_options.index(self.palette_name)
        self.status = "Elige una paleta de colores"

    def close_palette_menu(self):
        self.palette_menu_open = False

    def handle_palette_menu_key(self, key):
        if key == "\x1b":
            self.close_palette_menu()
        elif key == curses.KEY_UP:
            self.palette_index = (self.palette_index - 1) % len(self.palette_options)
        elif key == curses.KEY_DOWN:
            self.palette_index = (self.palette_index + 1) % len(self.palette_options)
        elif key in (curses.KEY_ENTER, 10, 13, "\n", "\r"):
            self.palette_name = self.palette_options[self.palette_index]
            self.init_syntax_colors()
            saved = self.save_palette_setting()
            self.close_palette_menu()
            if saved:
                self.status = f"Paleta aplicada: {self.palette_name}"
            else:
                self.status = f"Paleta aplicada: {self.palette_name} (no se pudo guardar)"
        elif key in ("q", "Q"):
            self.close_palette_menu()

    def draw_palette_menu(self, height, width):
        if not self.palette_menu_open:
            return
        panel_width = min(54, max(36, width - 4))
        panel_height = min(12, max(8, height - 4))
        left = max(1, (width - panel_width) // 2)
        top = max(1, (height - panel_height) // 2)
        right = min(width - 1, left + panel_width)
        bottom = min(height - 1, top + panel_height)

        try:
            for y in range(top, bottom):
                self.stdscr.addnstr(
                    y, left, " " * max(1, right - left),
                    max(1, right - left), curses.A_REVERSE
                )
            self.stdscr.addnstr(
                top, left + 2, " PALETAS DE COLORES ",
                max(1, panel_width - 4), curses.A_REVERSE | curses.A_BOLD
            )
            self.stdscr.addnstr(
                top + 2, left + 2, f"Actual: {self.palette_name}",
                max(1, panel_width - 4), curses.A_REVERSE
            )
            for index, name in enumerate(self.palette_options):
                y = top + 4 + index
                if y >= bottom - 1:
                    break
                marker = "● " if index == self.palette_index else "  "
                label = marker + name
                style = curses.A_REVERSE | curses.A_BOLD if index == self.palette_index else curses.A_REVERSE
                self.stdscr.addnstr(y, left + 3, label, max(1, panel_width - 6), style)
            self.stdscr.addnstr(
                bottom - 1, left + 2, "↑↓ elegir   Enter aplicar   Esc volver",
                max(1, panel_width - 4), curses.A_REVERSE
            )
        except curses.error:
            pass

    def draw_code_line(self, y, x, line, max_width):
        if max_width <= 0:
            return

        visible_line = line[self.scroll_x:self.scroll_x + max_width]
        if not self.syntax_enabled:
            self.stdscr.addnstr(y, x, visible_line, max_width)
            return

        keywords = (
            "abstract assert break case catch class const continue default do "
            "else enum extends final finally for goto if implements import "
            "instanceof interface native new package private protected public "
            "return static strictfp super switch synchronized this throw "
            "throws transient try volatile while var"
        ).split()
        types = (
            "boolean byte char double float int long short void "
            "String Object Integer Double Float Boolean Character "
            "Long Short Byte System Scanner Math Exception RuntimeException JOptionPane"
        ).split()

        token_pattern = re.compile(
            r'//.*|/\*.*?\*/|"(?:\\.|[^"\\])*"|'
            r"'(?:\\.|[^'\\])*'|"
            r'\b\d+(?:\.\d+)?(?:[fFdDlL])?\b|'
            r'\b[A-Za-z_$][\w$]*\b'
        )

        position = 0
        drawn = 0
        for match in token_pattern.finditer(visible_line):
            if drawn >= max_width:
                break

            if match.start() > position:
                plain = visible_line[position:match.start()]
                visible = plain[:max_width - drawn]
                if visible:
                    self.stdscr.addnstr(y, x + drawn, visible, len(visible))
                    drawn += len(visible)

            token = match.group(0)
            style = curses.A_NORMAL

            if token.startswith("//") or token.startswith("/*"):
                style = self.syntax_colors["comment"]
            elif token.startswith('"') or token.startswith("'"):
                style = self.syntax_colors["string"]
            elif re.fullmatch(r"\d+(?:\.\d+)?(?:[fFdDlL])?", token):
                style = self.syntax_colors["number"]
            elif token in keywords:
                style = self.syntax_colors["keyword"]
            elif token in types or token in COMMON_IMPORTS:
                style = self.syntax_colors["type"]
            elif re.match(r"^[A-Za-z_$]", token):
                following = visible_line[match.end():].lstrip()
                if following.startswith("("):
                    style = self.syntax_colors["method"]

            visible = token[:max_width - drawn]
            if visible:
                self.stdscr.addnstr(y, x + drawn, visible, len(visible), style)
                drawn += len(visible)
            position = match.end()

        if drawn < max_width and position < len(visible_line):
            tail = visible_line[position:position + max_width - drawn]
            if tail:
                self.stdscr.addnstr(y, x + drawn, tail, len(tail))

    # -------------------- PALETA DE COMANDOS INFERIOR (/) --------------------
    def filtered_commands(self):
        raw = self.command_input.strip().lower()
        query = raw[1:].strip() if raw.startswith("/") else raw
        if not query:
            return self.command_items
        return [
            item for item in self.command_items
            if query in item[0].lower() or query in item[1].lower()
        ]

    def open_command_palette(self):
        self.command_palette_open = True
        self.command_input = "/"
        self.command_index = 0
        self.status = "Escribe después de / (ej. paletas, temas, consola)"

    def close_command_palette(self):
        self.command_palette_open = False
        self.command_input = ""
        self.command_index = 0

    def execute_command(self, command):
        self.close_command_palette()
        if command == "/consola":
            self.console_visible = not self.console_visible
            self.status = "Consola visible" if self.console_visible else "Consola oculta"
        elif command == "/ayuda":
            self.status = "Comandos: /paletas de colores, /temas, /negritas, /consola, /configuracion"
        elif command == "/paletas de colores":
            self.open_palette_menu()
        elif command == "/temas":
            self.status = "La selección de temas estará disponible próximamente"
        elif command == "/negritas":
            self.status = "La configuración de negritas estará disponible próximamente"
        elif command == "/configuracion":
            self.status = "La configuración estará disponible próximamente"

    def handle_command_palette_key(self, key):
        commands = self.filtered_commands()
        if key == "\x1b":
            self.close_command_palette()
        elif key == curses.KEY_UP:
            self.command_index = max(0, self.command_index - 1)
        elif key == curses.KEY_DOWN:
            self.command_index = min(max(0, len(commands) - 1), self.command_index + 1)
        elif key in (curses.KEY_ENTER, 10, 13, "\n", "\r"):
            if commands:
                self.execute_command(commands[self.command_index][0])
            else:
                self.close_command_palette()
        elif key in (curses.KEY_BACKSPACE, 127, "\x7f", "\b"):
            if len(self.command_input) > 1:
                self.command_input = self.command_input[:-1]
            else:
                self.command_input = "/"
            self.command_index = 0
        elif isinstance(key, str) and key.isprintable():
            if not self.command_input.startswith("/"):
                self.command_input = "/" + self.command_input
            self.command_input += key
            self.command_index = 0

    def draw_command_palette(self, height, width):
        if not self.command_palette_open:
            return
        commands = self.filtered_commands()
        list_rows = min(len(commands), max(1, height - 5), 6)
        base_y = height - 2 - list_rows

        try:
            for idx, (cmd, desc) in enumerate(commands[:list_rows]):
                y = base_y + idx
                if y < 1:
                    break
                selected = idx == self.command_index
                style = curses.A_REVERSE | curses.A_BOLD if selected else curses.A_REVERSE
                text = f" {cmd:<22} {desc}"
                self.stdscr.addnstr(y, 1, text, max(1, width - 2), style)

            if not commands and base_y - 1 >= 1:
                self.stdscr.addnstr(
                    base_y - 1, 1, " Sin coincidencias para ese comando ",
                    max(1, width - 2), curses.A_REVERSE
                )

            bar_y = height - 2
            prompt_text = self.command_input if self.command_input.startswith("/") else "/" + self.command_input
            self.stdscr.move(bar_y, 0)
            self.stdscr.clrtoeol()
            self.stdscr.addnstr(
                bar_y, 1, f"{prompt_text}   [↑↓ elegir | Enter ejecutar | Esc cerrar]",
                max(1, width - 2), curses.A_REVERSE | curses.A_BOLD
            )
            self.stdscr.move(bar_y, min(1 + len(prompt_text), max(1, width - 2)))
        except curses.error:
            pass

    # -------------------- INTERFAZ --------------------
    def draw(self):
        self.stdscr.erase()
        height, width = self.stdscr.getmaxyx()
        if height < 6 or width < 30:
            self.stdscr.addstr(0, 0, "Terminal demasiado pequeña")
            self.stdscr.refresh()
            return

        if not self.lines:
            self.lines = [""]
        self.cursor_y = max(0, min(self.cursor_y, len(self.lines) - 1))
        self.cursor_x = max(0, min(self.cursor_x, len(self.lines[self.cursor_y])))
        filename = self.filepath.name if self.filepath else "Archivo nuevo"

        if self.console_visible and width >= 60:
            editor_width = width * 2 // 3
        else:
            editor_width = width
        console_start = editor_width
        console_width = width - console_start

        self.stdscr.addnstr(
            0, 1, f" TERMINAL PROGRAMMING | JAVA | {filename} [{self.palette_name}] ",
            max(0, editor_width - 2), curses.A_BOLD
        )

        if self.console_visible and width >= 60:
            for y in range(1, height - 2):
                self.stdscr.addch(y, console_start, curses.ACS_VLINE)
            self.stdscr.addnstr(
                0, console_start + 2, " CONSOLA ",
                max(0, console_width - 3), curses.A_BOLD
            )
            output_height = max(1, height - 5)
            visible_lines = self.console_lines[-output_height:]
            for index, line in enumerate(visible_lines):
                self.stdscr.addnstr(
                    index + 2, console_start + 2, line,
                    max(0, console_width - 4)
                )
            if self.java_process is not None:
                self.stdscr.addnstr(
                    height - 3, console_start + 2,
                    "> " + self.console_input,
                    max(0, console_width - 4), curses.A_REVERSE
                )
                self.stdscr.addnstr(
                    height - 2, console_start + 2,
                    "Enter: enviar | Ctrl+C: detener",
                    max(0, console_width - 4)
                )

        editor_height = max(1, height - 4)
        code_cols = max(1, editor_width - 8)
        if self.cursor_y < self.scroll_y:
            self.scroll_y = self.cursor_y
        elif self.cursor_y >= self.scroll_y + editor_height:
            self.scroll_y = self.cursor_y - editor_height + 1

        if self.cursor_x < self.scroll_x:
            self.scroll_x = self.cursor_x
        elif self.cursor_x >= self.scroll_x + code_cols:
            self.scroll_x = self.cursor_x - code_cols + 1

        for screen_y in range(editor_height):
            line_y = screen_y + self.scroll_y
            if line_y >= len(self.lines):
                break
            has_diag = line_y in self.diagnostics_by_line
            marker = "!" if has_diag else " "
            self.stdscr.addnstr(screen_y + 1, 1, f"{line_y + 1:03}{marker}", 4)
            self.draw_code_line(
                screen_y + 1, 6, self.lines[line_y],
                max(0, editor_width - 8)
            )

        if self.suggestions and height >= 9:
            self.stdscr.addnstr(
                height - 6, 1, f" SUGERENCIAS ({len(self.suggestions)}) ",
                max(0, editor_width - 2), curses.A_BOLD
            )
            for index, (shortcut, completion, import_pkg) in enumerate(self.suggestions[:3]):
                style = curses.A_REVERSE if index == self.suggestion_index else curses.A_NORMAL
                imp_tag = f" [import {import_pkg}]" if import_pkg else ""
                preview = completion.replace("\n", " ")
                self.stdscr.addnstr(
                    height - 5 + index, 2,
                    f"{preview} [{shortcut}]{imp_tag}",
                    max(0, editor_width - 4), style
                )

        status_line = self.status
        if self.last_diagnostic_summary:
            status_line = f"{self.last_diagnostic_summary}  |  {self.status}"
        self.stdscr.addnstr(height - 2, 1, status_line, max(0, width - 2))

        shortcuts = (
            "Ctrl+S Guardar | Ctrl+Z Deshacer | Ctrl+Y Rehacer | Ctrl+Espacio Sugerencias | "
            "Alt+Shift+F Acomodar | Alt+Shift+M /Comandos | Ctrl+Q Salir"
        )
        self.stdscr.addnstr(height - 1, 1, shortcuts, max(0, width - 2), curses.A_REVERSE)

        self.draw_palette_menu(height, width)
        self.draw_command_palette(height, width)

        if not self.console_active and not self.command_palette_open and not self.palette_menu_open:
            cy = self.cursor_y - self.scroll_y + 1
            cx = min(max(6, (self.cursor_x - self.scroll_x) + 6), editor_width - 1)
            if 1 <= cy < height - 2 and 0 <= cx < editor_width:
                self.stdscr.move(cy, cx)
        elif self.java_process is not None and self.console_visible and width >= 60:
            self.stdscr.move(
                height - 3,
                console_start + min(2 + len(self.console_input), console_width - 2),
            )
        self.stdscr.refresh()

    # -------------------- MOUSE --------------------
    def handle_mouse(self):
        try:
            _, mx, my, _, bstate = curses.getmouse()
        except curses.error:
            return

        if not (bstate & (curses.BUTTON1_CLICKED | curses.BUTTON1_PRESSED | curses.BUTTON1_DOUBLE_CLICKED)):
            return

        height, width = self.stdscr.getmaxyx()
        editor_width = (width * 2 // 3) if (self.console_visible and width >= 60) else width
        editor_height = max(1, height - 4)

        if 0 <= mx < editor_width and 1 <= my < 1 + editor_height:
            target_y = self.scroll_y + (my - 1)
            if 0 <= target_y < len(self.lines):
                self.cursor_y = target_y
                target_x = self.scroll_x + max(0, mx - 6)
                self.cursor_x = min(target_x, len(self.lines[self.cursor_y]))
                self.close_suggestions()
                if target_y in self.diagnostics_by_line:
                    self.status = f"Aviso L{target_y + 1}: " + "; ".join(self.diagnostics_by_line[target_y])
                else:
                    self.status = f"Cursor en línea {self.cursor_y + 1}, columna {self.cursor_x + 1}"

    # -------------------- CONSOLA JAVA --------------------
    def append_output(self, text):
        text = text.replace("\r", "")
        parts = text.split("\n")
        if not self.console_lines:
            self.console_lines = [""]
        self.console_lines[-1] += parts[0]
        self.console_lines.extend(parts[1:])
        self.console_lines = self.console_lines[-2000:]

    def poll_java_output(self):
        if self.java_process is None:
            return
        output = self.java_process.stdout
        try:
            while True:
                ready, _, _ = select.select([output], [], [], 0)
                if not ready:
                    break
                data = os.read(output.fileno(), 4096)
                if not data:
                    break
                self.append_output(data.decode("utf-8", errors="replace"))
        except (OSError, ValueError):
            pass

        if self.java_process.poll() is not None:
            code = self.java_process.returncode
            self.console_lines.append("")
            self.console_lines.append(f"Programa finalizado. Código: {code}")
            self.java_process = None
            self.console_active = False
            if self.java_temp is not None:
                self.java_temp.cleanup()
                self.java_temp = None
            self.status = "Ejecución finalizada"

    def send_console_input(self):
        if self.java_process is None:
            return
        value = self.console_input
        self.console_lines.append("> " + value)
        try:
            self.java_process.stdin.write((value + "\n").encode("utf-8"))
            self.java_process.stdin.flush()
            self.console_input = ""
        except (BrokenPipeError, OSError):
            self.console_lines.append("No se pudo enviar la entrada.")

    def stop_java(self):
        if self.java_process is None:
            return
        self.java_process.terminate()
        try:
            self.java_process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            self.java_process.kill()
            self.java_process.wait()
        self.java_process = None
        self.console_active = False
        if self.java_temp is not None:
            self.java_temp.cleanup()
            self.java_temp = None
        self.console_lines.append("Programa detenido.")
        self.status = "Ejecución detenida"

    # -------------------- ARCHIVOS --------------------
    def prompt(self, message):
        height, width = self.stdscr.getmaxyx()
        value = ""
        self.stdscr.timeout(-1)
        try:
            while True:
                self.stdscr.move(height - 2, 0)
                self.stdscr.clrtoeol()
                self.stdscr.addnstr(height - 2, 1, message + value, max(0, width - 2))
                self.stdscr.refresh()
                key = self.stdscr.get_wch()
                if key in ("\n", "\r", curses.KEY_ENTER):
                    return value
                if key == "\x1b":
                    return None
                if key in ("\b", "\x7f", curses.KEY_BACKSPACE):
                    value = value[:-1]
                elif isinstance(key, str) and key.isprintable():
                    value += key
        finally:
            self.stdscr.timeout(50)

    def save_as(self):
        name = self.prompt("Guardar como (Esc cancelar): ")
        if name is None:
            self.status = "Guardado cancelado"
            return
        if not name.strip():
            return
        path = Path(name).expanduser()
        if not path.is_absolute():
            path = Path.cwd() / path
        self.filepath = path.resolve()
        self.save_current()

    def save_current(self):
        if self.filepath is None:
            self.filepath = Path.cwd() / "Main.java"
        try:
            self.filepath.parent.mkdir(parents=True, exist_ok=True)
            self.filepath.write_text("\n".join(self.lines) + "\n", encoding="utf-8")
            self.status = f"Guardado: {self.filepath.name}"
        except OSError as error:
            self.status = f"Error al guardar: {error}"

    # -------------------- AUTOCOMPLETADO --------------------
    def autocomplete(self):
        line = self.lines[self.cursor_y]
        start = self.cursor_x
        while start > 0 and (line[start - 1].isalnum() or line[start - 1] in ("_", ".")):
            start -= 1
        prefix = line[start:self.cursor_x].lower()

        if not prefix:
            self.suggestions = SUGGESTIONS_CATALOG[:200]
        else:
            starts = [
                (k, comp, imp)
                for k, comp, imp in SUGGESTIONS_CATALOG
                if k.lower().startswith(prefix) or comp.lower().startswith(prefix)
            ]
            contains = [
                (k, comp, imp)
                for k, comp, imp in SUGGESTIONS_CATALOG
                if (prefix in k.lower() or prefix in comp.lower())
                and (k, comp, imp) not in starts
            ]
            self.suggestions = (starts + contains)[:300]

        self.suggestion_index = 0
        self.suggestion_start = start
        self.suggestion_end = self.cursor_x
        self.status = (
            f"{len(self.suggestions)} sugerencias (↑↓ y Enter)"
            if self.suggestions else "No hay sugerencias"
        )

    def accept_suggestion(self):
        if not self.suggestions:
            return
        _, completion, import_pkg = self.suggestions[self.suggestion_index]
        self.record_undo()
        line = self.lines[self.cursor_y]
        base_indent = " " * self.current_indent(line)

        if "\n" in completion:
            snippet_lines = [base_indent + s if i > 0 else s for i, s in enumerate(completion.splitlines())]
            before = line[:self.suggestion_start]
            after = line[self.suggestion_end:]
            first_piece = before + snippet_lines[0]
            if len(snippet_lines) == 1:
                self.lines[self.cursor_y] = first_piece + after
                self.cursor_x = len(first_piece)
            else:
                self.lines[self.cursor_y] = first_piece
                middle = snippet_lines[1:-1]
                last_piece = snippet_lines[-1] + after
                for offset, mid_line in enumerate(middle, start=1):
                    self.lines.insert(self.cursor_y + offset, mid_line)
                self.lines.insert(self.cursor_y + len(middle) + 1, last_piece)
                self.cursor_y += 1
                self.cursor_x = len(self.lines[self.cursor_y])
        else:
            self.lines[self.cursor_y] = (
                line[:self.suggestion_start] + completion + line[self.suggestion_end:]
            )
            self.cursor_x = self.suggestion_start + len(completion)

        added_import = self.ensure_import(import_pkg)
        self.close_suggestions()
        self.recompute_diagnostics()
        if added_import:
            self.status = f"Insertado {completion} + import {import_pkg};"
        else:
            self.status = f"Insertado: {completion.splitlines()[0]}"

    def close_suggestions(self):
        self.suggestions = []
        self.suggestion_index = 0

    # -------------------- EDICIÓN INTELIGENTE --------------------
    def current_indent(self, text):
        return len(text) - len(text.lstrip(" "))

    def new_line(self):
        current = self.lines[self.cursor_y]
        before = current[:self.cursor_x]
        after = current[self.cursor_x:]
        base_indent = self.current_indent(before)
        trimmed_before = before.rstrip()
        trimmed_after = after.lstrip()
        opens_block = trimmed_before.endswith("{")

        self.record_undo()
        self.lines[self.cursor_y] = before.rstrip()

        if opens_block and trimmed_after.startswith("}"):
            closing = trimmed_after
            inner_indent = " " * (base_indent + 4)
            outer_indent = " " * base_indent
            self.lines.insert(self.cursor_y + 1, inner_indent)
            self.lines.insert(self.cursor_y + 2, outer_indent + closing)
            self.cursor_y += 1
            self.cursor_x = len(inner_indent)
        else:
            indent = base_indent + (4 if opens_block else 0)
            new_text = " " * indent + after.lstrip() if not after.strip() else " " * indent + after
            self.lines.insert(self.cursor_y + 1, new_text)
            self.cursor_y += 1
            self.cursor_x = len(" " * indent)

        self.recompute_diagnostics()

    def insert_character(self, char):
        line = self.lines[self.cursor_y]

        if char in ("}", ")", "]", '"', "'") and self.cursor_x < len(line):
            if line[self.cursor_x] == char:
                self.cursor_x += 1
                self.recompute_diagnostics()
                return

        if char == "}" and line[:self.cursor_x].strip() == "":
            leading = self.current_indent(line[:self.cursor_x])
            if leading >= 4:
                remove = min(4, leading)
                self.record_undo()
                self.lines[self.cursor_y] = (
                    line[:leading - remove] + line[leading:self.cursor_x] + line[self.cursor_x:]
                )
                self.cursor_x -= remove
                line = self.lines[self.cursor_y]

        self.record_undo()
        line = self.lines[self.cursor_y]
        if char in self.PAIRS:
            closing = self.PAIRS[char]
            if char in ('"', "'") and self.cursor_x > 0 and line[self.cursor_x - 1] == "\\":
                self.lines[self.cursor_y] = line[:self.cursor_x] + char + line[self.cursor_x:]
                self.cursor_x += 1
                self.recompute_diagnostics()
                return
            self.lines[self.cursor_y] = line[:self.cursor_x] + char + closing + line[self.cursor_x:]
            self.cursor_x += 1
        else:
            self.lines[self.cursor_y] = line[:self.cursor_x] + char + line[self.cursor_x:]
            self.cursor_x += len(char)

        self.recompute_diagnostics()

    def backspace(self):
        line = self.lines[self.cursor_y]
        if self.cursor_x > 0:
            if self.cursor_x < len(line) and line[self.cursor_x - 1] in self.PAIRS:
                opener = line[self.cursor_x - 1]
                if line[self.cursor_x] == self.PAIRS[opener]:
                    self.record_undo()
                    self.lines[self.cursor_y] = line[:self.cursor_x - 1] + line[self.cursor_x + 1:]
                    self.cursor_x -= 1
                    self.recompute_diagnostics()
                    return
            prefix = line[:self.cursor_x]
            if prefix.strip() == "" and len(prefix) >= 4 and len(prefix) % 4 == 0:
                self.record_undo()
                self.lines[self.cursor_y] = line[:self.cursor_x - 4] + line[self.cursor_x:]
                self.cursor_x -= 4
                self.recompute_diagnostics()
                return
            self.record_undo()
            self.lines[self.cursor_y] = line[:self.cursor_x - 1] + line[self.cursor_x:]
            self.cursor_x -= 1
        elif self.cursor_y > 0:
            self.record_undo()
            previous = self.lines[self.cursor_y - 1]
            self.cursor_x = len(previous)
            self.lines[self.cursor_y - 1] += self.lines[self.cursor_y]
            self.lines.pop(self.cursor_y)
            self.cursor_y -= 1

        self.recompute_diagnostics()

    def delete(self):
        line = self.lines[self.cursor_y]
        if self.cursor_x < len(line):
            if line[self.cursor_x] in self.PAIRS and self.cursor_x + 1 < len(line):
                if line[self.cursor_x + 1] == self.PAIRS[line[self.cursor_x]]:
                    self.record_undo()
                    self.lines[self.cursor_y] = line[:self.cursor_x] + line[self.cursor_x + 2:]
                    self.recompute_diagnostics()
                    return
            self.record_undo()
            self.lines[self.cursor_y] = line[:self.cursor_x] + line[self.cursor_x + 1:]
        elif self.cursor_y < len(self.lines) - 1:
            self.record_undo()
            self.lines[self.cursor_y] += self.lines[self.cursor_y + 1]
            self.lines.pop(self.cursor_y + 1)

        self.recompute_diagnostics()

    def move_line(self, direction):
        target = self.cursor_y + direction
        if target < 0 or target >= len(self.lines):
            return
        self.record_undo()
        self.lines[self.cursor_y], self.lines[target] = self.lines[target], self.lines[self.cursor_y]
        self.cursor_y = target
        self.recompute_diagnostics()
        self.status = "Línea movida"

    # -------------------- BUSCAR / REEMPLAZAR --------------------
    def find_next(self, term):
        if not term:
            return
        start_y, start_x = self.cursor_y, self.cursor_x
        total = len(self.lines)
        for offset in range(total):
            y = (start_y + offset) % total
            start = start_x if offset == 0 else 0
            index = self.lines[y].find(term, start)
            if index == -1 and offset == 0:
                index = self.lines[y].find(term, 0)
            if index >= 0:
                self.cursor_y, self.cursor_x = y, index
                self.search_term = term
                self.status = f"Encontrado: {term}"
                return
        self.status = f"No encontrado: {term}"

    def search(self):
        term = self.prompt("Buscar: ")
        if term is None or not term:
            return
        self.find_next(term)

    def replace(self):
        term = self.prompt("Buscar texto: ")
        if term is None or not term:
            return
        replacement = self.prompt("Reemplazar por: ")
        if replacement is None:
            return
        count = sum(line.count(term) for line in self.lines)
        if count == 0:
            self.status = f"No encontrado: {term}"
            return
        self.record_undo()
        self.lines = [line.replace(term, replacement) for line in self.lines]
        self.recompute_diagnostics()
        self.status = f"Reemplazos realizados: {count}"

    # -------------------- EJECUCIÓN JAVA --------------------
    def uses_joptionpane(self, code: str) -> bool:
        code_no_strings = re.sub(r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'', "", code)
        code_no_block_comments = re.sub(r"/\*.*?\*/", "", code_no_strings, flags=re.DOTALL)
        code_clean = re.sub(r"//.*", "", code_no_block_comments)
        return re.search(r"\bJOptionPane\b", code_clean) is not None

    def launch_in_external_terminal(self, java_cmd: str, cwd: str) -> bool:
        shell_cmd = (
            f"{java_cmd}; status=$?; "
            "echo ''; echo \"Programa finalizado (código: $status).\"; "
            "read -r -p 'Presiona Enter para cerrar...'"
        )
        candidates = [
            ["foot", "--", "bash", "-lc", shell_cmd],
            ["kitty", "bash", "-lc", shell_cmd],
            ["gnome-terminal", "--", "bash", "-lc", shell_cmd],
            ["xterm", "-e", "bash", "-lc", shell_cmd],
        ]
        for args in candidates:
            try:
                subprocess.Popen(args, cwd=cwd, start_new_session=True)
                return True
            except (FileNotFoundError, OSError):
                continue
        return False



#####################################################################################################3

    def handle_console_key(self, key):
        if key in (3, "\x03"):
            self.stop_java()
        elif key in ("\n", "\r", curses.KEY_ENTER):
            self.send_console_input()
        elif key in (curses.KEY_BACKSPACE, 127, "\x7f", "\b"):
            self.console_input = self.console_input[:-1]
        elif isinstance(key, str) and key.isprintable():
            self.console_input += key

    def handle_key(self, key):
        if self.palette_menu_open:
            self.handle_palette_menu_key(key)
            return True
        if key == 1001:
            self.open_command_palette()
            return True

        if self.command_palette_open:
            self.handle_command_palette_key(key)
            return True

        if self.console_active:
            self.handle_console_key(key)
            return True

        if self.suggestions:
            if key == curses.KEY_UP:
                self.suggestion_index = max(0, self.suggestion_index - 1)
                return True
            if key == curses.KEY_DOWN:
                self.suggestion_index = min(len(self.suggestions) - 1, self.suggestion_index + 1)
                return True
            if key in (curses.KEY_ENTER, 10, 13, "\n", "\r"):
                self.accept_suggestion()
                return True
            if key == "\x1b":
                self.close_suggestions()
                return True
            self.close_suggestions()

        # Atajos de edición (antes de tratar retroceso).
        if key in (26, "\x1a"):
            self.undo()
        elif key in (25, "\x19"):
            self.redo()
        elif key in (6, "\x06"):
            self.search()
        elif key in (8, "\x08"):
            self.replace()
        elif key in (17, "\x11"):
            return False
        elif key in (19, "\x13"):
            self.save_current()
        elif key in (7, "\x07"):
            self.save_as()
        elif key in (18, "\x12"):
            self.run_java()
        elif key in (5, "\x05"):
            if self.last_error_line is not None:
                self.cursor_y = max(0, min(len(self.lines) - 1, self.last_error_line - 1))
                self.cursor_x = 0
                self.status = f"Saltaste a la línea {self.last_error_line} del último error"
            else:
                self.status = "No hay errores registrados"
        elif key in (20, "\x14"):
            self.status = "JOptionPane se ejecuta en una terminal externa automáticamente"
        elif key in (15, "\x0f"):
            self.console_visible = not self.console_visible
        elif key in (0, "\x00"):
            self.autocomplete()
        elif key in (curses.KEY_ENTER, 10, 13, "\n", "\r"):
            self.new_line()
        elif key in (curses.KEY_BACKSPACE, 127, "\x7f"):
            self.backspace()
        elif key == curses.KEY_DC:
            self.delete()
        elif key == curses.KEY_UP:
            self.cursor_y = max(0, self.cursor_y - 1)
            self.cursor_x = min(self.cursor_x, len(self.lines[self.cursor_y]))
        elif key == curses.KEY_DOWN:
            self.cursor_y = min(len(self.lines) - 1, self.cursor_y + 1)
            self.cursor_x = min(self.cursor_x, len(self.lines[self.cursor_y]))
        elif key == getattr(curses, "KEY_SR", -999):
            self.move_line(-1)
        elif key == getattr(curses, "KEY_SF", -998):
            self.move_line(1)
        elif key == curses.KEY_LEFT:
            if self.cursor_x > 0:
                self.cursor_x -= 1
            elif self.cursor_y > 0:
                self.cursor_y -= 1
                self.cursor_x = len(self.lines[self.cursor_y])
        elif key == curses.KEY_RIGHT:
            if self.cursor_x < len(self.lines[self.cursor_y]):
                self.cursor_x += 1
            elif self.cursor_y < len(self.lines) - 1:
                self.cursor_y += 1
                self.cursor_x = 0
        elif key == curses.KEY_HOME:
            self.cursor_x = 0
        elif key == curses.KEY_END:
            self.cursor_x = len(self.lines[self.cursor_y])
        elif key in (9, "\t"):
            self.record_undo()
            line = self.lines[self.cursor_y]
            self.lines[self.cursor_y] = line[:self.cursor_x] + self.INDENT + line[self.cursor_x:]
            self.cursor_x += 4
        elif isinstance(key, str) and key.isprintable():
            self.insert_character(key)
        return True

    def run(self):
        self.stdscr.timeout(50)
        while True:
            self.poll_java_output()
            self.draw()
            try:
                key = self.stdscr.get_wch()
                # En muchos terminales, Ctrl+Alt+M llega como ESC seguido de Enter.
                # Se reconoce esa secuencia sin cambiar el comportamiento normal de Enter.
                if key == "\x1b":
                    self.stdscr.timeout(25)
                    try:
                        following = self.stdscr.get_wch()
                    except curses.error:
                        following = None
                    finally:
                        self.stdscr.timeout(50)
                    if following in ("\n", "\r", curses.KEY_ENTER):
                        key = 1001
                    elif following is not None:
                        try:
                            curses.unget_wch(following)
                        except curses.error:
                            pass
            except curses.error:
                continue
            if not self.handle_key(key):
                break
        if self.java_process is not None:
            self.stop_java()

    def run_java(self):
        if self.java_process is not None:
            self.status = "Ya hay un programa ejecutándose"
            return
        self.save_current()
        if self.filepath is None:
            return
        self.console_visible = True
        self.console_lines = [
            f"Archivo: {self.filepath.name}",
            "Compilando Java...",
            "------------------------------",
        ]
        self.console_input = ""
        try:
            code = self.filepath.read_text(encoding="utf-8")
            match = re.search(r"^\s*package\s+([\w.]+)\s*;", code, re.MULTILINE)
            package = match.group(1) + "." if match else ""
            class_name = package + self.filepath.stem
            temp_dir = tempfile.TemporaryDirectory()
            result = subprocess.run(
                ["javac", "-d", temp_dir.name, str(self.filepath)],
                cwd=str(self.filepath.parent),
                capture_output=True,
                text=True,
            )
            if result.stdout:
                self.console_lines.extend(result.stdout.splitlines())
            if result.stderr:
                self.console_lines.extend(result.stderr.splitlines())
            if result.returncode != 0:
                self.console_lines.append("La compilación falló.")
                err_line, hints = self.explain_javac_error(result.stderr or "")
                if hints:
                    self.console_lines.append("")
                    self.console_lines.append("PISTAS PARA CORREGIR:")
                    self.console_lines.extend(hints)
                    self.last_error_line = err_line
                    if err_line is not None:
                        self.cursor_y = max(0, min(len(self.lines) - 1, err_line - 1))
                        self.cursor_x = 0
                    self.status = hints[0]
                else:
                    self.status = "Error de compilación"
                temp_dir.cleanup()
                return
            self.console_lines.append("Compilación correcta.")
            if self.uses_joptionpane(code):
                self.java_temp = temp_dir
                java_cmd = shlex.join(["java", "-cp", temp_dir.name, class_name])
                if self.launch_in_external_terminal(java_cmd, str(self.filepath.parent)):
                    self.console_lines.append("JOptionPane detectado: abierto en ventana/terminal aparte.")
                    self.status = "JOptionPane ejecutándose aparte"
                else:
                    self.console_lines.append("No se encontró una terminal externa compatible.")
                    temp_dir.cleanup()
                    self.java_temp = None
                    self.status = "Error al abrir ventana/terminal"
                return
            self.java_temp = temp_dir
            self.console_lines.extend([
                "------------------------------",
                "EJECUTANDO PROGRAMA",
                "------------------------------",
            ])
            self.java_process = subprocess.Popen(
                ["java", "-cp", temp_dir.name, class_name],
                cwd=str(self.filepath.parent),
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                bufsize=0,
            )
            self.console_active = True
            self.status = "Java ejecutándose en consola"
        except Exception as error:
            self.console_lines.append(f"Error: {error}")
            self.status = "Error al ejecutar Java"

######################################################################################################################

    def explain_javac_error(self, stderr_text: str):
        hints = []
        first_line = None

        for raw_line in stderr_text.splitlines():
            match = re.search(r":(\d+):\s*error:\s*(.+)", raw_line)
            if not match:
                continue

            line_num = int(match.group(1))
            msg = match.group(2).strip()
            if first_line is None:
                first_line = line_num

            if "';' expected" in msg:
                tip = f"Línea {line_num}: Revisa si falta un punto y coma (;) al final de la instrucción."
            elif "cannot find symbol" in msg:
                tip = f"Línea {line_num}: Revisa si escribiste mal el nombre de una variable/método o si te falta un 'import'."
            elif "should be declared in a file named" in msg:
                name_match = re.search(r"named\s+([\w.]+)", msg)
                expected_file = name_match.group(1) if name_match else "el nombre de la clase"
                tip = f"Línea {line_num}: La clase 'public' debe llamarse igual que el archivo ({expected_file})."
            elif "reached end of file while parsing" in msg:
                tip = f"Línea {line_num}: Se llegó al final del archivo y falta cerrar alguna llave '}}'."
            elif "incompatible types" in msg:
                tip = f"Línea {line_num}: Estás mezclando tipos de datos distintos (por ejemplo, texto con número o int con boolean)."
            elif "illegal start of expression" in msg:
                tip = f"Línea {line_num}: Hay un símbolo o llave fuera de lugar antes de esta expresión."
            elif "unclosed string literal" in msg:
                tip = f"Línea {line_num}: Un texto entre comillas dobles \"...\" quedó abierto sin cerrar."
            else:
                tip = f"Línea {line_num}: Revisa la sintaxis cerca de esta línea ({msg})."

            if tip not in hints:
                hints.append(tip)

        return first_line, hints

###################################################################################################################


def main(stdscr):
    curses.cbreak()
    curses.noecho()
    stdscr.keypad(True)
    try:
        curses.mousemask(curses.ALL_MOUSE_EVENTS | curses.REPORT_MOUSE_POSITION)
    except curses.error:
        pass

    original = None
    try:
        fd = sys.stdin.fileno()
        original = termios.tcgetattr(fd)
        attributes = termios.tcgetattr(fd)
        attributes[0] &= ~termios.IXON
        if hasattr(termios, "VSUSP"):
            attributes[6][termios.VSUSP] = b"\x00"
        termios.tcsetattr(fd, termios.TCSANOW, attributes)
        editor = JavaEditor(stdscr)
        editor.run()
    finally:
        if original is not None:
            try:
                termios.tcsetattr(sys.stdin.fileno(), termios.TCSANOW, original)
            except termios.error:
                pass


if __name__ == "__main__":
    curses.wrapper(main)
