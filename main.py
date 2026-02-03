import re
import sys
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk, scrolledtext
from typing import List, Tuple, Dict, Set, Any

from lxml import etree


class NamingStyleDetector:
    @staticmethod
    def detect_style(name: str) -> str:
        if not name or not isinstance(name, str):
            return 'Неизвестный'

        if '_' in name and name.replace('_', '').isalnum() and name.isupper():
            return 'SCREAMING_SNAKE_CASE'
        if '_' in name and name.replace('_', '').isalnum() and name.islower():
            return 'snake_case'
        if '-' in name and name.replace('-', '').isalnum() and name.islower():
            return 'kebab-case'
        if name[0].islower() and re.search(r'[A-Z0-9]', name):
            return 'camelCase'
        if name[0].isupper() and re.search(r'[A-Z0-9]', name[1:] if len(name) > 1 else ''):
            return 'PascalCase'
        if name.islower() and any(c.isdigit() for c in name):
            return 'snake_case'
        if name.isupper() and any(c.isdigit() for c in name):
            return 'SCREAMING_SNAKE_CASE'

        return 'Неизвестный'

    @staticmethod
    def analyze_file(filepath: Path) -> tuple[str, dict[Any, Any]] | tuple[str, dict[str, int | Any]] | tuple[
        str, dict[str, str]]:
        try:
            tree = etree.parse(str(filepath))
            root = tree.getroot()
            ns = {'xs': 'http://www.w3.org/2001/XMLSchema'}

            names = []
            for elem in root.xpath('.//*[@name]', namespaces=ns):
                if NamingStyleDetector._is_inside_excluded_container(elem):
                    continue

                name = elem.get('name')
                if name and ':' not in name:
                    names.append(name)

            if not names:
                return 'unknown', {}

            style_counts = {}
            for name in names:
                style = NamingStyleDetector.detect_style(name)
                style_counts[style] = style_counts.get(style, 0) + 1

            valid_styles = {k: v for k, v in style_counts.items() if k != 'unknown'}
            if not valid_styles:
                return 'unknown', style_counts

            dominant_style = max(valid_styles.items(), key=lambda x: x[1])[0]
            return dominant_style, style_counts

        except Exception as e:
            return 'error', {'error': str(e)}

    @staticmethod
    def _is_inside_excluded_container(elem: etree.Element) -> bool:
        EXCLUDED_ELEMENTS = {'enumeration', 'pattern', 'documentation', 'annotation'}
        parent = elem.getparent()
        while parent is not None:
            tag = etree.QName(parent.tag).localname
            if tag in EXCLUDED_ELEMENTS:
                return True
            parent = parent.getparent()
        return False


class NameConverter:

    @staticmethod
    def split_name(name: str) -> List[str]:
        parts = re.findall(
            r'[A-Z]+(?=[A-Z][a-z0-9]|$)|'
            r'[A-Z]?[a-z]+(?=[0-9A-Z]|$)|'
            r'[0-9]+(?=[A-Z]|$)|'
            r'[A-Z][a-z0-9]*',
            name
        )
        result = []
        for part in parts:
            if part.isdigit() and result and result[-1][-1].isalpha():
                result[-1] += part
            else:
                result.append(part)
        return [p for p in result if p and not p.isspace()]

    @staticmethod
    def to_snake_case(name: str) -> str:
        words = NameConverter.split_name(name)
        return '_'.join(word.lower() for word in words) if words else name

    @staticmethod
    def to_camel_case(name: str) -> str:
        words = NameConverter.split_name(name)
        if not words:
            return name
        return words[0].lower() + ''.join(word.capitalize() for word in words[1:])

    @staticmethod
    def to_pascal_case(name: str) -> str:
        words = NameConverter.split_name(name)
        return ''.join(word.capitalize() for word in words) if words else name

    @staticmethod
    def to_kebab_case(name: str) -> str:
        words = NameConverter.split_name(name)
        return '-'.join(word.lower() for word in words) if words else name

    @staticmethod
    def to_screaming_snake_case(name: str) -> str:
        words = NameConverter.split_name(name)
        return '_'.join(word.upper() for word in words) if words else name

    @staticmethod
    def convert(name: str, target_style: str) -> str:
        converters = {
            'snake_case': NameConverter.to_snake_case,
            'camelCase': NameConverter.to_camel_case,
            'PascalCase': NameConverter.to_pascal_case,
            'kebab-case': NameConverter.to_kebab_case,
            'SCREAMING_SNAKE_CASE': NameConverter.to_screaming_snake_case,
        }
        converter = converters.get(target_style)
        return converter(name) if converter else name


class XSDDependencyResolver:
    def __init__(self, base_dir: Path):
        self.base_dir = base_dir
        self.ns = {'xs': 'http://www.w3.org/2001/XMLSchema'}
        self.processed_files: Set[Path] = set()
        self.dependencies: Dict[Path, List[Dict]] = {}
        self.style = ttk.Style()

    def resolve_dependencies(self, file_path: Path) -> List[Path]:
        if file_path in self.processed_files:
            return []

        self.processed_files.add(file_path)
        dependencies = []

        try:
            tree = etree.parse(str(file_path))
            root = tree.getroot()

            for elem in root.xpath('.//xs:import | .//xs:include', namespaces=self.ns):
                schema_location = elem.get('schemaLocation')
                if schema_location:
                    dep_path = (file_path.parent / schema_location).resolve()

                    if dep_path.exists() and dep_path not in dependencies:
                        dependencies.append(dep_path)
                        nested_deps = self.resolve_dependencies(dep_path)
                        dependencies.extend([d for d in nested_deps if d not in dependencies])

            self.dependencies[file_path] = self._extract_dependency_info(tree, file_path)

        except Exception as e:
            print(f"Ошибка при разрешении зависимостей {file_path.name}: {e}")

        return dependencies

    def _extract_dependency_info(self, tree: etree.ElementTree, file_path: Path) -> List[Dict]:
        root = tree.getroot()
        deps = []

        namespaces = {}
        for attr_name, attr_value in root.attrib.items():
            if attr_name.startswith('xmlns:'):
                prefix = attr_name.split(':', 1)[1]
                namespaces[prefix] = attr_value

        for elem in root.xpath('.//xs:import | .//xs:include', namespaces=self.ns):
            dep_info = {
                'type': etree.QName(elem.tag).localname,
                'schemaLocation': elem.get('schemaLocation'),
                'namespace': elem.get('namespace') if etree.QName(elem.tag).localname == 'import' else None,
                'prefix': None,
                'target_file': None
            }

            ns_uri = dep_info['namespace'] or ''
            for prefix, uri in namespaces.items():
                if uri == ns_uri:
                    dep_info['prefix'] = prefix
                    break

            if dep_info['schemaLocation']:
                target_path = (file_path.parent / dep_info['schemaLocation']).resolve()
                if target_path.exists():
                    dep_info['target_file'] = target_path

            deps.append(dep_info)

        return deps

    def get_all_files_in_batch(self, initial_files: List[Path]) -> List[Path]:
        all_files = set(initial_files)

        for file_path in initial_files:
            if file_path.exists():
                deps = self.resolve_dependencies(file_path)
                all_files.update(deps)

        return sorted(all_files)


class XSDConverter:
    EXCLUDED_ELEMENTS = {'enumeration', 'pattern', 'documentation', 'annotation'}
    REF_ATTRIBUTES = ['ref', 'type', 'base', 'substitutionGroup']

    def __init__(self, base_dir: Path):
        self.base_dir = base_dir
        self.ns = {'xs': 'http://www.w3.org/2001/XMLSchema'}
        self.global_name_mapping: Dict[str, str] = {}

    def build_global_mapping(self, files: List[Path], target_style: str,
                             rename_complex_types: bool,
                             rename_simple_types: bool,
                             rename_elements: bool,
                             rename_attributes: bool) -> Dict[str, str]:
        mapping = {}

        for file_path in files:
            try:
                tree = etree.parse(str(file_path))
                root = tree.getroot()

                xpaths = []
                if rename_elements:
                    xpaths.append(('.//xs:element[@name]', 'element'))
                if rename_attributes:
                    xpaths.append(('.//xs:attribute[@name]', 'attribute'))
                if rename_complex_types:
                    xpaths.append(('.//xs:complexType[@name]', 'complexType'))
                if rename_simple_types:
                    xpaths.append(('.//xs:simpleType[@name]', 'simpleType'))

                for xpath, category in xpaths:
                    for elem in root.xpath(xpath, namespaces=self.ns):
                        if self._is_inside_excluded_container(elem):
                            continue
                        old_name = elem.get('name')
                        if old_name and ':' not in old_name:
                            new_name = NameConverter.convert(old_name, target_style)
                            if old_name != new_name:
                                mapping[old_name] = new_name

            except Exception as e:
                print(f"Ошибка при маппинге для {file_path.name}: {e}")

        self.global_name_mapping = mapping
        return mapping

    def convert_files(self, files: List[Path], output_dir: Path, target_style: str,
                      rename_complex_types: bool,
                      rename_simple_types: bool,
                      rename_elements: bool,
                      rename_attributes: bool,
                      file_suffix: str) -> Tuple[bool, List[Dict]]:

        self.build_global_mapping(files, target_style,
                                  rename_complex_types,
                                  rename_simple_types,
                                  rename_elements,
                                  rename_attributes)

        if not self.global_name_mapping:
            return False, [{"file": f, "success": False, "message": "Нет имен для конвертации", "stats": {}} for f in
                           files]

        results = []

        path_mapping = {}
        for file_path in files:
            new_filename = f"{file_path.stem}{file_suffix}{file_path.suffix}"
            path_mapping[file_path] = new_filename

        for file_path in files:
            try:
                parser = etree.XMLParser(remove_blank_text=False, resolve_entities=False)
                tree = etree.parse(str(file_path), parser)
                root = tree.getroot()

                stats = self._apply_renaming(root)

                schema_updates = self._update_schema_locations(root, path_mapping, file_path)
                stats['schemaLocation_updates'] = schema_updates

                new_filename = f"{file_path.stem}{file_suffix}{file_path.suffix}"
                output_path = output_dir / new_filename

                output_path.parent.mkdir(parents=True, exist_ok=True)

                tree.write(str(output_path),
                           pretty_print=True,
                           xml_declaration=True,
                           encoding='UTF-8')

                results.append({
                    "file": file_path,
                    "output_file": output_path,
                    "success": True,
                    "message": "Успешно",
                    "stats": stats
                })

            except Exception as e:
                results.append({
                    "file": file_path,
                    "success": False,
                    "message": f"Ошибка: {str(e)}",
                    "stats": {}
                })

        return True, results

    def _is_inside_excluded_container(self, elem: etree.Element) -> bool:
        parent = elem.getparent()
        while parent is not None:
            tag = etree.QName(parent.tag).localname
            if tag in self.EXCLUDED_ELEMENTS:
                return True
            parent = parent.getparent()
        return False

    def _apply_renaming(self, root: etree.Element) -> Dict:
        if not self.global_name_mapping:
            return {'name': 0, 'ref': 0, 'type': 0, 'base': 0, 'substitutionGroup': 0}

        stats = {attr: 0 for attr in ['name'] + self.REF_ATTRIBUTES}

        for elem in root.xpath('.//*[@name or @ref or @type or @base or @substitutionGroup]', namespaces=self.ns):
            if self._is_inside_excluded_container(elem):
                continue

            old_name = elem.get('name')
            if old_name and ':' not in old_name and old_name in self.global_name_mapping:
                elem.set('name', self.global_name_mapping[old_name])
                stats['name'] += 1

            for attr in self.REF_ATTRIBUTES:
                value = elem.get(attr)
                if not value:
                    continue

                if ':' in value:
                    prefix, local_name = value.rsplit(':', 1)
                    if local_name in self.global_name_mapping:
                        new_value = f"{prefix}:{self.global_name_mapping[local_name]}"
                        elem.set(attr, new_value)
                        stats[attr] += 1

                elif value in self.global_name_mapping:
                    elem.set(attr, self.global_name_mapping[value])
                    stats[attr] += 1

        return stats

    def _update_schema_locations(self, root: etree.Element, path_mapping: Dict[Path, str], current_file: Path) -> int:

        updates = 0

        for elem in root.xpath('.//xs:import | .//xs:include', namespaces=self.ns):
            schema_location = elem.get('schemaLocation')
            if not schema_location:
                continue

            target_path = (current_file.parent / schema_location).resolve()

            if target_path in path_mapping:
                new_location = path_mapping[target_path]
                elem.set('schemaLocation', new_location)
                updates += 1

        return updates

class ToolTip:
    def __init__(self, widget, text, delay=500):
        self.widget = widget
        self.text = text
        self.delay = delay
        self.tooltip_window = None
        self.id = None

        widget.bind("<Enter>", self.schedule_show)
        widget.bind("<Leave>", self.hide)
        widget.bind("<ButtonPress>", self.hide)

    def schedule_show(self, event=None):
        self.id = self.widget.after(self.delay, self.show)

    def show(self, event=None):
        if self.tooltip_window or not self.text:
            return

        x = self.widget.winfo_rootx() + 20
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 5

        self.tooltip_window = tw = tk.Toplevel(self.widget)
        tw.wm_overrideredirect(True)
        tw.wm_geometry(f"+{x}+{y}")
        tw.wm_attributes("-topmost", True)

        label = ttk.Label(
            tw,
            text=self.text,
            justify=tk.LEFT,
            background="#ffffe0",
            relief=tk.SOLID,
            borderwidth=1,
            padding=5,
            font=("TkDefaultFont", 9)
        )
        label.pack()

        tw.bind("<Leave>", lambda e: self.hide())
        self.widget.bind("<Leave>", lambda e: self.widget.after(200, self.hide))

    def hide(self, event=None):
        if self.id:
            self.widget.after_cancel(self.id)
            self.id = None
        if self.tooltip_window:
            self.tooltip_window.destroy()
            self.tooltip_window = None

class XSDConverterGUI:
    STYLES = ['snake_case', 'camelCase', 'PascalCase', 'kebab-case', 'SCREAMING_SNAKE_CASE']

    def __init__(self, root):
        self.root = root
        self.root.title("XSD Naming Style Converter")
        self.root.geometry("550x800")
        self.root.minsize(550, 800)

        self.files_to_convert = []
        self.output_dir = None

        self.create_widgets()
        self.create_menu()

    def create_menu(self):
        menubar = tk.Menu(self.root)

        file_menu = tk.Menu(menubar, tearoff=0)
        file_menu.add_command(label="Выбрать файлы", command=self.select_files)
        file_menu.add_command(label="Выбрать директорию сохранения", command=self.select_output_dir)
        file_menu.add_separator()
        file_menu.add_command(label="Выход", command=self.root.quit)
        menubar.add_cascade(label="Файл", menu=file_menu)

        help_menu = tk.Menu(menubar, tearoff=0)
        help_menu.add_command(label="О программе", command=self.show_about)
        menubar.add_cascade(label="Справка", menu=help_menu)

        self.root.config(menu=menubar)

    def create_widgets(self):
        main_frame = ttk.Frame(self.root)
        main_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)

        control_frame = ttk.Frame(main_frame, padding="5")
        control_frame.pack(fill=tk.X, padx=0, pady=5)

        ttk.Button(control_frame, text="📁 Выбрать XSD файлы", command=self.select_files, width=35).grid(row=0,
        column=0,
        padx=5,
        pady=5,
        sticky="w")
        self.files_label = ttk.Label(control_frame, text="Не выбрано файлов", foreground="gray")
        self.files_label.grid(row=0, column=1, padx=5, pady=5, sticky="w")

        ttk.Button(control_frame, text="📁 Выбрать директорию сохранения", command=self.select_output_dir,
                   width=35).grid(row=1, column=0, padx=5, pady=5, sticky="w")
        self.output_label = ttk.Label(control_frame, text="Не выбрана директория", foreground="gray")
        self.output_label.grid(row=1, column=1, padx=5, pady=5, sticky="w")

        style_frame = ttk.LabelFrame(main_frame, text="Настройки конвертации", padding="10")
        style_frame.pack(fill=tk.X, padx=0, pady=5)

        ttk.Label(style_frame, text="Текущий стиль:").grid(row=0, column=0, padx=5, pady=5, sticky="w")
        self.current_style_var = tk.StringVar(value="не определен")
        ttk.Label(style_frame, textvariable=self.current_style_var, foreground="blue",
                  font=("TkDefaultFont", 10, "bold")).grid(row=0, column=1, padx=5, pady=5, sticky="w")

        ttk.Label(style_frame, text="Нужный стиль:").grid(row=1, column=0, padx=5, pady=5, sticky="w")
        self.target_style_var = tk.StringVar(value="snake_case")
        style_combo = ttk.Combobox(style_frame, textvariable=self.target_style_var, values=self.STYLES,
                                   state="readonly", width=25)
        style_combo.grid(row=1, column=1, padx=5, pady=5, sticky="w")

        ttk.Label(style_frame, text="Суффикс для имен файлов:").grid(row=2, column=0, padx=5, pady=5, sticky="w")
        self.suffix_var = tk.StringVar(value="_canvas")
        ttk.Entry(style_frame, textvariable=self.suffix_var, width=25).grid(row=2, column=1, padx=5, pady=5, sticky="w")

        info_label = ttk.Label(
            style_frame,
            text="❓",
            foreground="grey",
            font=("TkDefaultFont", 10),
            cursor="hand2"  # курсор "рука" при наведении
        )
        info_label.grid(row=2, column=2, padx=(2, 0), pady=5, sticky="w")
        ToolTip(
            info_label,
            "Добавляется после названия оригинального файла\n"
            "Пример: schema.xsd → schema_canvas.xsd\n"
            "чтобы не перезаписывать исходные схемы\n"
            "если стереть префикс, схемы будут перезаписаны\n"
        )

        options_frame = ttk.LabelFrame(
            main_frame,
            text="Что переименовывать",
            padding="5",
            )
        options_frame.pack(fill=tk.X, padx=0, pady=5)

        self.rename_elements_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(options_frame, text="Элементы (<xs:element>)", variable=self.rename_elements_var).grid(row=0,
        column=0,
        padx=10,
        pady=5,
        sticky="w")

        self.rename_attributes_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(options_frame, text="Атрибуты (<xs:attribute>)", variable=self.rename_attributes_var).grid(
            row=0, column=1, padx=10, pady=5, sticky="w")

        self.rename_complex_types_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(options_frame, text="Комплексные типы (<xs:complexType>)",
                        variable=self.rename_complex_types_var).grid(row=1, column=0, padx=10, pady=5, sticky="w")

        self.rename_simple_types_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(options_frame, text="Простые типы (<xs:simpleType>)",
                        variable=self.rename_simple_types_var).grid(row=1, column=1, padx=10, pady=5, sticky="w")

        note_frame = ttk.Frame(options_frame)
        note_frame.grid(row=2, column=0, columnspan=3, padx=10, pady=5, sticky="w")
        ttk.Label(note_frame, text="Автоматически обрабатываются:",
                  foreground="green", font=("TkDefaultFont", 9, "bold")).pack(anchor="w")

        ttk.Label(note_frame, text="   • Межсхемные ссылки (import/include)", foreground="green",
                  font=("TkDefaultFont", 9)).pack(anchor="w")

        ttk.Label(note_frame, text="   • Ссылки с префиксами (mst:TypeName → mst:type_name)", foreground="green",
                  font=("TkDefaultFont", 9)).pack(anchor="w")

        ttk.Label(note_frame, text="   • Атрибуты schemaLocation", foreground="green", font=("TkDefaultFont", 9)).pack(
            anchor="w")

        ttk.Label(note_frame,
                  text="Не обрабатываются:\n"
                       "<xs:enumeration>, <xs:pattern>,\n"
                       "<xs:documentation>, <!--комментарии-->",
                  foreground="gray", font=("TkDefaultFont", 9)).pack(anchor="w")

        btn_frame_top = ttk.Frame(main_frame, padding="5")
        btn_frame_top.pack(fill=tk.X, padx=0, pady=0)

        buttons_center_frame = ttk.Frame(btn_frame_top)
        buttons_center_frame.pack(expand=True)

        btn_frame_top = ttk.Frame(main_frame, padding="5")
        btn_frame_top.pack(fill=tk.X, padx=0, pady=0)


        buttons_center_frame = ttk.Frame(btn_frame_top)
        buttons_center_frame.pack(expand=True)

        ttk.Button(
            buttons_center_frame,
            text="Анализировать стили XSD-схем",
            command=self.analyze_files,
            width=30
        ).pack(side=tk.LEFT, padx=(0, 5))

        ttk.Button(
            buttons_center_frame,
            text="Показать зависимости XSD-схем",
            command=self.show_dependencies,
            width=30
        ).pack(side=tk.LEFT, padx=(10, 5))

        action_frame = ttk.Frame(main_frame, padding="5")
        action_frame.pack(fill=tk.X, padx=0, pady=0)

        tk.Button(
            action_frame,
            text="Изменить стили",
            command=self.start_conversion,
            bg="#4CAF50",
            fg="white",
            activebackground="#388E3C",
            activeforeground="white",
            font=("TkDefaultFont", 10, "bold"),
            padx=15,
            pady=8,
            relief=tk.RAISED,
            borderwidth=1,
            cursor="hand2"
        ).pack(pady=(0, 5), fill=tk.X)

        ttk.Button(
            action_frame,
            text="Очистить журнал",
            command=self.clear_log,
            width=25
        ).pack(pady=(5, 0), fill=tk.X)


        log_frame = ttk.LabelFrame(main_frame, text="Журнал", padding="10")
        log_frame.pack(fill=tk.BOTH, expand=True, padx=0, pady=5)

        self.log_text = scrolledtext.ScrolledText(log_frame, wrap=tk.WORD, height=15, font=("Courier", 9))
        self.log_text.pack(fill=tk.BOTH, expand=True)
        self.log_text.config(state=tk.DISABLED)

    def log(self, message: str, level: str = "info"):
        self.log_text.config(state=tk.NORMAL)
        prefix = {
            "info": "ℹ️",
            "success": "✅",
            "warning": "⚠️",
            "error": "❌",
            "debug": "🔍",
            "link": "🔗"
        }.get(level, "ℹ️")

        color = {
            "info": "black",
            "success": "green",
            "warning": "orange",
            "error": "red",
            "debug": "purple",
            "link": "#1e88e5"
        }.get(level, "black")

        self.log_text.insert(tk.END, f"{prefix} {message}\n", level)
        self.log_text.tag_configure(level, foreground=color)
        self.log_text.see(tk.END)
        self.log_text.config(state=tk.DISABLED)
        self.root.update_idletasks()

    def clear_log(self):
        self.log_text.config(state=tk.NORMAL)
        self.log_text.delete("1.0", tk.END)
        self.log_text.config(state=tk.DISABLED)

    def select_files(self):
        files = filedialog.askopenfilenames(
            title="Выберите XSD файлы",
            filetypes=[("XSD Files", "*.xsd"), ("All Files", "*.*")]
        )

        if files:
            self.files_to_convert = [Path(f) for f in files]
            count = len(self.files_to_convert)
            self.files_label.config(
                text=f"{count} файлов выбрано",
                foreground="green" if count > 0 else "gray"
            )
            self.log(f"Выбрано файлов: {count}", "info")
            for f in self.files_to_convert[:3]:  # Показываем первые 3 файла
                self.log(f"   • {f.name}", "info")
            if count > 3:
                self.log(f"   ... и еще {count - 3} файлов", "info")

    def select_output_dir(self):
        directory = filedialog.askdirectory(title="Выберите директорию для сохранения")

        if directory:
            self.output_dir = Path(directory)
            self.output_label.config(
                text=str(self.output_dir),
                foreground="green"
            )
            self.log(f"Директория сохранения: {self.output_dir}", "info")

    def analyze_files(self):
        if not self.files_to_convert:
            messagebox.showwarning("Ошибка", "Сначала выберите XSD файлы!")
            return

        self.clear_log()
        self.log("Анализ стилей", "info")
        self.log("-" * 60, "info")

        style_stats = {}
        all_styles = []

        for filepath in self.files_to_convert:
            style, details = NamingStyleDetector.analyze_file(filepath)
            style_stats[filepath] = (style, details)
            if style not in ('unknown', 'error'):
                all_styles.append(style)
            status = "✅" if style not in ('unknown', 'error') else "⚠️"
            self.log(f"{status} {filepath.name}: {style}", "info" if style not in ('error',) else "warning")

            if style == 'error':
                self.log(f"Ошибка: {details.get('error', 'неизвестная ошибка')}", "error")
            elif details and style != 'unknown':
                top_styles = sorted(details.items(), key=lambda x: x[1], reverse=True)[:3]
                detail_str = ', '.join(f'{s}={c}' for s, c in top_styles)
                self.log(f"Статистика: {detail_str}", "info")

        if all_styles:
            dominant_style = max(set(all_styles), key=all_styles.count)
            self.current_style_var.set(dominant_style)
            self.log(f"Основной стиль: {dominant_style}", "success")
        else:
            self.current_style_var.set("не определен")
            self.log("Не удалось определить стиль", "warning")

    def show_dependencies(self):
        if not self.files_to_convert:
            messagebox.showwarning("Ошибка", "Сначала выберите XSD файлы!")
            return

        self.clear_log()
        self.log("Анализ зависимостей (import/include)", "info")
        self.log("-" * 60, "info")

        base_dir = self.files_to_convert[0].parent
        resolver = XSDDependencyResolver(base_dir)
        all_files = resolver.get_all_files_in_batch(self.files_to_convert)

        self.log(f"Найдено файлов для обработки: {len(all_files)}", "success")
        self.log("Основные файлы:", "info")
        for f in self.files_to_convert:
            self.log(f"{f.name}", "success")

        deps = [f for f in all_files if f not in self.files_to_convert]
        if deps:
            self.log("Зависимости:", "link")
            for f in deps:
                rel_path = f.relative_to(base_dir) if base_dir in f.parents else f.name
                self.log(f"{rel_path}", "link")

        self.log("\n" + "=" * 60, "info")
        self.log("При конвертации ВСЕ файлы будут обработаны,", "info")
        self.log("включая обновление меж-схемных ссылок и schemaLocation", "info")

    def start_conversion(self):
        if not self.files_to_convert:
            messagebox.showwarning("Ошибка", "Сначала выберите XSD файлы!")
            return

        if not self.output_dir:
            messagebox.showwarning("Ошибка", "Сначала выберите директорию для сохранения!")
            return

        if not any([
            self.rename_elements_var.get(),
            self.rename_attributes_var.get(),
            self.rename_complex_types_var.get(),
            self.rename_simple_types_var.get()
        ]):
            messagebox.showwarning("Ошибка", "Выберите хотя бы один элемент для переименования!")
            return

        target_style = self.target_style_var.get()
        current_style = self.current_style_var.get()
        file_suffix = self.suffix_var.get().strip()
        if file_suffix and not file_suffix.startswith(('_', '-')):
            file_suffix = '_' + file_suffix

        base_dir = self.files_to_convert[0].parent
        resolver = XSDDependencyResolver(base_dir)
        all_files = resolver.get_all_files_in_batch(self.files_to_convert)

        warning_msg = ""
        deps = [f for f in all_files if f not in self.files_to_convert]
        if deps:
            warning_msg = f"\n\nВАЖНО: Будут также обработаны {len(deps)} зависимых файлов:\n"
            for f in deps[:5]:
                warning_msg += f"• {f.name}\n"
            if len(deps) > 5:
                warning_msg += f"... и еще {len(deps) - 5} файлов\n"
            warning_msg += "\nВсе файлы будут переименованы с суффиксом и сохранены в указанную директорию."

        selected_items = []
        if self.rename_elements_var.get(): selected_items.append("элементы")
        if self.rename_attributes_var.get(): selected_items.append("атрибуты")
        if self.rename_complex_types_var.get(): selected_items.append("complexType")
        if self.rename_simple_types_var.get(): selected_items.append("simpleType")

        if not messagebox.askyesno(
                "Подтверждение конвертации",
                f"Будет обработано: {len(all_files)} файлов (включая зависимости){warning_msg}\n\n"
                f"Основные файлы:\n" + "\n".join(f"  • {f.name}" for f in self.files_to_convert) + "\n\n"
                f"Целевой стиль именования: {target_style}\n"
                f"Суффикс файлов: {file_suffix}\n"
                f"Переименовывать: {', '.join(selected_items)}\n\n"
                "Гарантированная обработка:\n"
                "   • Имен элементов и типов\n"
                "   • Ссылок type/ref/base (включая межсхемные с префиксами)\n"
                "   • Атрибутов schemaLocation в import/include\n\n"
                "Исключаются: enumeration, pattern, documentation, комментарии\n\n"
                "Продолжить?"
        ):
            return

        self.clear_log()
        self.log("ОшибкаКонвертация со всеми зависимостями...", "info")
        self.log(f"Целевой стиль: {target_style}", "info")
        self.log(f"Директория сохранения: {self.output_dir}", "info")
        self.log(f"Суффикс файлов: {file_suffix}", "info")
        self.log(f"Файлов для обработки: {len(all_files)}", "info")
        if deps:
            self.log(f"   • Основных: {len(self.files_to_convert)}", "info")
            self.log(f"   • Зависимостей: {len(deps)}", "link")
        self.log("-" * 70, "info")

        # Выполняем конвертацию
        converter = XSDConverter(base_dir)
        success, results = converter.convert_files(
            all_files,
            self.output_dir,
            target_style,
            self.rename_complex_types_var.get(),
            self.rename_simple_types_var.get(),
            self.rename_elements_var.get(),
            self.rename_attributes_var.get(),
            file_suffix
        )

        success_count = sum(1 for r in results if r["success"])
        error_count = len(results) - success_count

        self.log("\n" + "=" * 70, "info")
        self.log(f"✅ Успешно обработано: {success_count}/{len(results)} файлов",
                 "success" if success_count > 0 else "warning")

        for result in results:
            status_icon = "✅" if result["success"] else "❌"
            level = "success" if result["success"] else "error"
            filename = result["file"].name
            self.log(f"{status_icon} {filename}", level)

            if result["success"]:
                stats = result["stats"]
                total = sum(v for k, v in stats.items() if k != 'schemaLocation_updates')
                self.log(f"Имен заменено: {stats.get('name', 0)}", "info")
                self.log(f"Ссылок 'type' обновлено: {stats.get('type', 0)}", "info")
                if stats.get('schemaLocation_updates', 0) > 0:
                    self.log(f"schemaLocation обновлено: {stats['schemaLocation_updates']}", "link")
                self.log(f"Всего изменений: {total}", "success")
                self.log(f"→ {result['output_file'].name}", "info")
            else:
                self.log(f"Ошибка: {result['message']}", "error")

        self.log("\n" + "=" * 70, "info")
        self.log(f"📁 Все результаты сохранены в: {self.output_dir}", "info")
        self.log("=" * 70, "info")

        messagebox.showinfo(
            "Готово",
            f"Конвертация завершена!\n\n"
            f"Успешно: {success_count}\n"
            f"Ошибок: {error_count}\n\n"
            f"Обработано файлов: {len(results)}\n"
            f"Результаты в:\n{self.output_dir}"
        )

    def show_about(self):
        messagebox.showinfo(
            "О программе",
            "XSD Naming Style Converter\n"
            "\n"
            "Ключевые возможности:\n"
            "• Корректная обработка цифр в именах и элементах\n"
            "• Полное обновление ссылок (type/ref/base)\n"
            "• Автоматическое обнаружение зависимостей (import/include)\n"
            "• Согласованная конвертация всех связанных схем\n"
            "• Обработка ссылок с префиксами (xsd:TypeName → xsd:type_name)\n"
            "• Автоматическое обновление schemaLocation\n"
            "• Запрет на конвертацию enumeration/pattern/documentation\n"
            "\n"
            "Для корректной работы межсхемных ссылок\n"
            "рекомендуется конвертировать ВСЕ связанные схемы одновременно\n"
        )

def main():
    try:
        from lxml import etree
    except ImportError:
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror(
            "Ошибка",
            "Требуется пакет lxml!\n\n"
            "Установите командой:\n"
            "pip install lxml"
        )
        sys.exit(1)

    root = tk.Tk()
    try:
        from tkinter import ttk
        style = ttk.Style()
        if 'clam' in style.theme_names():
            style.theme_use('clam')
        style.configure("Accent.TButton", font=("TkDefaultFont", 10, "bold"))
    except:
        pass

    app = XSDConverterGUI(root)
    root.mainloop()

if __name__ == '__main__':
    main()