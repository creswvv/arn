import csv
import os
import shutil
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from datetime import datetime
import unittest


DATA_DIR = "warehouse_data"
BACKUP_DIR = "warehouse_backups"

FILES = {
    "materials": os.path.join(DATA_DIR, "materials.csv"),
    "receipts": os.path.join(DATA_DIR, "receipts.csv"),
    "issues": os.path.join(DATA_DIR, "issues.csv"),
    "operations": os.path.join(DATA_DIR, "operations.csv"),
    "suppliers": os.path.join(DATA_DIR, "suppliers.csv"),
}

HEADERS = {
    "materials": [
        "sku", "name", "category", "manufacturer", "unit",
        "price", "quantity", "min_stock", "planned_stock", "location"
    ],
    "receipts": [
        "doc_no", "date", "supplier", "sku", "material_name",
        "quantity", "price", "total", "responsible"
    ],
    "issues": [
        "doc_no", "date", "op_type", "recipient", "project_obj",
        "sku", "material_name", "quantity", "purpose", "responsible"
    ],
    "operations": [
        "date", "op_type", "sku", "material_name", "quantity",
        "new_balance", "responsible", "basis"
    ],
    "suppliers": [
        "supplier", "deliveries_count", "total_cost", "materials_list"
    ],
}

CATEGORIES = [
    "Смеси", "Кирпич", "Пиломатериалы", "Металлопрокат", "Кровля",
    "Утеплители", "Краски", "Отделка", "Крепёж", "Инструменты", "Другие"
]

UNITS = [
    "шт", "кг", "т", "м", "м²", "м³", "уп", "меш"
]

OP_TYPES_ISSUE = ["Выдача", "Списание"]
ALL_OP_TYPES = [
    "Поступление", "Выдача", "Возврат", "Списание", "Инвентаризационная корректировка"
]


class WarehouseCore:
    """Ядро бизнес-логики и работы с данными (CSV)."""

    def __init__(self, data_dir=DATA_DIR, backup_dir=BACKUP_DIR):
        self.data_dir = data_dir
        self.backup_dir = backup_dir
        self.files = {
            k: os.path.join(self.data_dir, f"{k}.csv") for k in HEADERS
        }
        self.materials = {}  # sku -> dict
        self.receipts = []
        self.issues = []
        self.operations = []
        self.suppliers = {}  # name -> dict
        self.load_warnings = []

    def ensure_dirs(self):
        os.makedirs(self.data_dir, exist_ok=True)
        os.makedirs(self.backup_dir, exist_ok=True)

    def load_all(self):
        self.ensure_dirs()
        self.load_warnings.clear()
        self.materials.clear()
        self.receipts.clear()
        self.issues.clear()
        self.operations.clear()
        self.suppliers.clear()

        # 1. Материалы
        mat_rows = self._read_csv("materials")
        for idx, row in enumerate(mat_rows, start=2):
            try:
                sku = row["sku"].strip()
                if not sku or sku in self.materials:
                    raise ValueError("Пустой или дублирующийся артикул")
                price = float(row["price"])
                qty = float(row["quantity"])
                min_s = float(row["min_stock"])
                plan_s = float(row.get("planned_stock") or (min_s * 2 if min_s > 0 else 10))
                if price < 0 or qty < 0 or min_s < 0 or plan_s < 0:
                    raise ValueError("Отрицательные числовые параметры")
                self.materials[sku] = {
                    "sku": sku,
                    "name": row["name"].strip(),
                    "category": row["category"].strip(),
                    "manufacturer": row["manufacturer"].strip(),
                    "unit": row["unit"].strip(),
                    "price": price,
                    "quantity": qty,
                    "min_stock": min_s,
                    "planned_stock": plan_s,
                    "location": row["location"].strip(),
                }
            except Exception as e:
                self.load_warnings.append(f"materials.csv (строка {idx}): {e}")

        # 2. Поступления
        for idx, row in enumerate(self._read_csv("receipts"), start=2):
            try:
                self.receipts.append({
                    "doc_no": row["doc_no"].strip(),
                    "date": row["date"].strip(),
                    "supplier": row["supplier"].strip(),
                    "sku": row["sku"].strip(),
                    "material_name": row["material_name"].strip(),
                    "quantity": float(row["quantity"]),
                    "price": float(row["price"]),
                    "total": float(row["total"]),
                    "responsible": row["responsible"].strip(),
                })
            except Exception as e:
                self.load_warnings.append(f"receipts.csv (строка {idx}): {e}")

        # 3. Выдача и списание
        for idx, row in enumerate(self._read_csv("issues"), start=2):
            try:
                self.issues.append({
                    "doc_no": row["doc_no"].strip(),
                    "date": row["date"].strip(),
                    "op_type": row.get("op_type", "Выдача").strip(),
                    "recipient": row["recipient"].strip(),
                    "project_obj": row["project_obj"].strip(),
                    "sku": row["sku"].strip(),
                    "material_name": row["material_name"].strip(),
                    "quantity": float(row["quantity"]),
                    "purpose": row["purpose"].strip(),
                    "responsible": row["responsible"].strip(),
                })
            except Exception as e:
                self.load_warnings.append(f"issues.csv (строка {idx}): {e}")

        # 4. Журнал операций
        for idx, row in enumerate(self._read_csv("operations"), start=2):
            try:
                self.operations.append({
                    "date": row["date"].strip(),
                    "op_type": row["op_type"].strip(),
                    "sku": row["sku"].strip(),
                    "material_name": row["material_name"].strip(),
                    "quantity": float(row["quantity"]),
                    "new_balance": float(row["new_balance"]),
                    "responsible": row["responsible"].strip(),
                    "basis": row["basis"].strip(),
                })
            except Exception as e:
                self.load_warnings.append(f"operations.csv (строка {idx}): {e}")

        # 5. Поставщики
        self.rebuild_suppliers()
        self.save_all()

    def _read_csv(self, key):
        path = self.files[key]
        if not os.path.exists(path):
            self._write_csv(key, [])
            return []
        rows = []
        try:
            with open(path, "r", encoding="utf-8-sig", newline="") as f:
                reader = csv.DictReader(f, delimiter=";")
                if not reader.fieldnames or not set(HEADERS[key]).issubset(set(reader.fieldnames)):
                    self.load_warnings.append(
                        f"Файл {os.path.basename(path)} повреждён или имеет неверные заголовки. Создан заново."
                    )
                    self._write_csv(key, [])
                    return []
                for row in reader:
                    rows.append(row)
        except Exception as e:
            self.load_warnings.append(f"Ошибка чтения {os.path.basename(path)}: {e}")
        return rows

    def _write_csv(self, key, rows):
        self.ensure_dirs()
        path = self.files[key]
        with open(path, "w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=HEADERS[key], delimiter=";")
            writer.writeheader()
            for r in rows:
                writer.writerow({col: r.get(col, "") for col in HEADERS[key]})

    def save_all(self):
        self.rebuild_suppliers()
        self._write_csv("materials", list(self.materials.values()))
        self._write_csv("receipts", self.receipts)
        self._write_csv("issues", self.issues)
        self._write_csv("operations", self.operations)
        self._write_csv("suppliers", list(self.suppliers.values()))

    def create_backup(self):
        self.save_all()
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        target = os.path.join(self.backup_dir, f"backup_{stamp}")
        os.makedirs(target, exist_ok=True)
        for key, path in self.files.items():
            if os.path.exists(path):
                shutil.copy2(path, os.path.join(target, os.path.basename(path)))
        return target

    # --- Генерация номеров документов ---
    def next_receipt_number(self):
        max_num = 0
        for r in self.receipts:
            doc = r["doc_no"]
            if doc.startswith("IN-"):
                try:
                    max_num = max(max_num, int(doc.split("-")[1]))
                except ValueError:
                    pass
        return f"IN-{max_num + 1:04d}"

    def next_issue_number(self):
        max_num = 0
        for r in self.issues:
            doc = r["doc_no"]
            if doc.startswith("OUT-"):
                try:
                    max_num = max(max_num, int(doc.split("-")[1]))
                except ValueError:
                    pass
        return f"OUT-{max_num + 1:04d}"

    # --- Валидация и операции с материалами ---
    @staticmethod
    def parse_non_negative_float(val_str, field_name, allow_zero=True):
        s = str(val_str).strip().replace(",", ".")
        if not s:
            raise ValueError(f"Поле «{field_name}» не должно быть пустым.")
        try:
            val = float(s)
        except ValueError:
            raise ValueError(f"Поле «{field_name}» должно быть числом.")
        if allow_zero and val < 0:
            raise ValueError(f"Поле «{field_name}» не может быть отрицательным.")
        if not allow_zero and val <= 0:
            raise ValueError(f"Поле «{field_name}» должно быть больше нуля.")
        return round(val, 4)

    def add_material(self, sku, name, category, manufacturer, unit, price, quantity, min_stock, location, planned_stock=None):
        sku = sku.strip()
        name = name.strip()
        category = category.strip()
        manufacturer = manufacturer.strip()
        unit = unit.strip()
        location = location.strip()

        if not all([sku, name, category, manufacturer, unit, location]):
            raise ValueError("Заполните все обязательные поля карточки материала.")
        if sku in self.materials:
            raise ValueError(f"Материал с артикулом «{sku}» уже существует.")
        if category not in CATEGORIES:
            raise ValueError("Выберите корректную категорию из списка.")
        if unit not in UNITS:
            raise ValueError("Выберите корректную единицу измерения из списка.")

        price_val = self.parse_non_negative_float(price, "Цена", allow_zero=False)
        qty_val = self.parse_non_negative_float(quantity, "Количество", allow_zero=True)
        min_val = self.parse_non_negative_float(min_stock, "Минимальный остаток", allow_zero=True)
        if planned_stock is None or str(planned_stock).strip() == "":
            plan_val = max(min_val * 2, qty_val, 10.0)
        else:
            plan_val = self.parse_non_negative_float(planned_stock, "Плановый запас", allow_zero=False)

        item = {
            "sku": sku,
            "name": name,
            "category": category,
            "manufacturer": manufacturer,
            "unit": unit,
            "price": price_val,
            "quantity": qty_val,
            "min_stock": min_val,
            "planned_stock": plan_val,
            "location": location,
        }
        self.materials[sku] = item
        if qty_val > 0:
            self.log_operation(
                date_str=datetime.now().strftime("%Y-%m-%d"),
                op_type="Поступление",
                sku=sku,
                material_name=name,
                quantity=qty_val,
                new_balance=qty_val,
                responsible="Система",
                basis="Начальный ввод остатков",
            )
        self.save_all()
        return item

    def update_material(self, orig_sku, sku, name, category, manufacturer, unit, price, quantity, min_stock, location, planned_stock=None):
        if orig_sku not in self.materials:
            raise ValueError("Исходный материал не найден.")
        sku = sku.strip()
        name = name.strip()
        category = category.strip()
        manufacturer = manufacturer.strip()
        unit = unit.strip()
        location = location.strip()

        if not all([sku, name, category, manufacturer, unit, location]):
            raise ValueError("Все поля должны быть заполнены.")
        if sku != orig_sku and sku in self.materials:
            raise ValueError(f"Артикул «{sku}» уже занят другим материалом.")
        if category not in CATEGORIES:
            raise ValueError("Выберите корректную категорию из списка.")
        if unit not in UNITS:
            raise ValueError("Выберите корректную единицу измерения из списка.")

        price_val = self.parse_non_negative_float(price, "Цена", allow_zero=False)
        qty_val = self.parse_non_negative_float(quantity, "Количество", allow_zero=True)
        min_val = self.parse_non_negative_float(min_stock, "Минимальный остаток", allow_zero=True)
        if planned_stock is None or str(planned_stock).strip() == "":
            plan_val = max(min_val * 2, qty_val, 10.0)
        else:
            plan_val = self.parse_non_negative_float(planned_stock, "Плановый запас", allow_zero=False)

        old_qty = self.materials[orig_sku]["quantity"]
        if sku != orig_sku:
            del self.materials[orig_sku]

        self.materials[sku] = {
            "sku": sku,
            "name": name,
            "category": category,
            "manufacturer": manufacturer,
            "unit": unit,
            "price": price_val,
            "quantity": qty_val,
            "min_stock": min_val,
            "planned_stock": plan_val,
            "location": location,
        }
        if abs(qty_val - old_qty) > 1e-9:
            self.log_operation(
                date_str=datetime.now().strftime("%Y-%m-%d"),
                op_type="Инвентаризационная корректировка",
                sku=sku,
                material_name=name,
                quantity=round(qty_val - old_qty, 4),
                new_balance=qty_val,
                responsible="Оператор",
                basis="Редактирование карточки материала",
            )
        self.save_all()

    def delete_material(self, sku):
        if sku not in self.materials:
            raise ValueError("Материал не найден.")
        if self.materials[sku]["quantity"] > 0:
            raise ValueError(
                f"Невозможно удалить материал «{self.materials[sku]['name']}»: "
                f"текущий остаток составляет {self.materials[sku]['quantity']} {self.materials[sku]['unit']} (должен быть 0)."
            )
        del self.materials[sku]
        self.save_all()

    # --- Складские операции ---
    def register_receipt(self, doc_no, date_str, supplier, sku, quantity, purchase_price, responsible, update_catalog_price=False):
        doc_no = doc_no.strip()
        date_str = self._validate_date(date_str)
        supplier = supplier.strip()
        responsible = responsible.strip()

        if not all([doc_no, supplier, sku, responsible]):
            raise ValueError("Заполните все поля накладной поступления.")
        if any(r["doc_no"] == doc_no for r in self.receipts):
            raise ValueError(f"Накладная с номером «{doc_no}» уже зарегистрирована.")
        if sku not in self.materials:
            raise ValueError("Выбранный материал не найден в каталоге.")

        qty_val = self.parse_non_negative_float(quantity, "Количество", allow_zero=False)
        price_val = self.parse_non_negative_float(purchase_price, "Закупочная цена", allow_zero=False)
        total_val = round(qty_val * price_val, 2)

        mat = self.materials[sku]
        mat["quantity"] = round(mat["quantity"] + qty_val, 4)
        if update_catalog_price:
            mat["price"] = price_val

        rec = {
            "doc_no": doc_no,
            "date": date_str,
            "supplier": supplier,
            "sku": sku,
            "material_name": mat["name"],
            "quantity": qty_val,
            "price": price_val,
            "total": total_val,
            "responsible": responsible,
        }
        self.receipts.append(rec)
        self.log_operation(
            date_str=date_str,
            op_type="Поступление",
            sku=sku,
            material_name=mat["name"],
            quantity=qty_val,
            new_balance=mat["quantity"],
            responsible=responsible,
            basis=f"Накладная {doc_no} ({supplier})",
        )
        self.save_all()
        return rec

    def register_issue(self, doc_no, date_str, op_type, recipient, project_obj, sku, quantity, purpose, responsible):
        doc_no = doc_no.strip()
        date_str = self._validate_date(date_str)
        op_type = op_type.strip()
        recipient = recipient.strip()
        project_obj = project_obj.strip()
        purpose = purpose.strip()
        responsible = responsible.strip()

        if not all([doc_no, op_type, recipient, project_obj, sku, purpose, responsible]):
            raise ValueError("Заполните все поля документа выдачи/списания.")
        if any(r["doc_no"] == doc_no for r in self.issues):
            raise ValueError(f"Документ с номером «{doc_no}» уже существует.")
        if sku not in self.materials:
            raise ValueError("Выбранный материал не найден.")

        qty_val = self.parse_non_negative_float(quantity, "Количество", allow_zero=False)
        mat = self.materials[sku]

        if op_type == "Возврат":
            mat["quantity"] = round(mat["quantity"] + qty_val, 4)
        else:
            if qty_val > mat["quantity"]:
                raise ValueError(
                    f"Недостаточно материала на складе! Доступно: {mat['quantity']} {mat['unit']}, запрошено: {qty_val} {mat['unit']}."
                )
            new_q = round(mat["quantity"] - qty_val, 4)
            if new_q < 0:
                raise ValueError("Отрицательный остаток недопустим.")
            mat["quantity"] = new_q

        issue_rec = {
            "doc_no": doc_no,
            "date": date_str,
            "op_type": op_type,
            "recipient": recipient,
            "project_obj": project_obj,
            "sku": sku,
            "material_name": mat["name"],
            "quantity": qty_val,
            "purpose": purpose,
            "responsible": responsible,
        }
        self.issues.append(issue_rec)
        self.log_operation(
            date_str=date_str,
            op_type=op_type,
            sku=sku,
            material_name=mat["name"],
            quantity=qty_val if op_type == "Возврат" else -qty_val,
            new_balance=mat["quantity"],
            responsible=responsible,
            basis=f"{doc_no}: {project_obj} ({purpose})",
        )
        self.save_all()
        return issue_rec

    def run_inventory_adjustment(self, sku, fact_qty_str, responsible, basis="Плановая инвентаризация"):
        if sku not in self.materials:
            raise ValueError("Материал не найден.")
        responsible = responsible.strip()
        if not responsible:
            raise ValueError("Укажите ответственное лицо при инвентаризации.")
        fact_qty = self.parse_non_negative_float(fact_qty_str, "Фактический остаток", allow_zero=True)
        mat = self.materials[sku]
        book_qty = mat["quantity"]
        diff = round(fact_qty - book_qty, 4)
        mat["quantity"] = fact_qty

        if abs(diff) > 1e-9:
            self.log_operation(
                date_str=datetime.now().strftime("%Y-%m-%d"),
                op_type="Инвентаризационная корректировка",
                sku=sku,
                material_name=mat["name"],
                quantity=diff,
                new_balance=fact_qty,
                responsible=responsible,
                basis=f"{basis} (учёт: {book_qty}, факт: {fact_qty})",
            )
        self.save_all()
        return book_qty, fact_qty, diff

    def log_operation(self, date_str, op_type, sku, material_name, quantity, new_balance, responsible, basis):
        self.operations.append({
            "date": date_str,
            "op_type": op_type,
            "sku": sku,
            "material_name": material_name,
            "quantity": round(quantity, 4),
            "new_balance": round(new_balance, 4),
            "responsible": responsible,
            "basis": basis,
        })

    @staticmethod
    def _validate_date(date_str):
        s = date_str.strip()
        try:
            datetime.strptime(s, "%Y-%m-%d")
        except ValueError:
            raise ValueError("Дата должна быть в формате ГГГГ-ММ-ДД (например, 2026-12-13).")
        return s

    # --- Аналитика, отчёты, закупки ---
    def get_deficit_materials(self):
        res = []
        for m in self.materials.values():
            if m["quantity"] <= m["min_stock"]:
                planned = max(m.get("planned_stock", m["min_stock"] * 2), m["min_stock"])
                to_order = max(0.0, round(planned - m["quantity"], 4))
                res.append({
                    **m,
                    "planned": planned,
                    "to_order": to_order,
                    "order_cost": round(to_order * m["price"], 2),
                })
        return res

    def get_statistics(self):
        total_items = len(self.materials)
        total_qty = round(sum(m["quantity"] for m in self.materials.values()), 4)
        total_cost = round(sum(m["quantity"] * m["price"] for m in self.materials.values()), 2)
        zero_items = sum(1 for m in self.materials.values() if m["quantity"] == 0)
        deficit_items = sum(1 for m in self.materials.values() if m["quantity"] <= m["min_stock"])
        return {
            "total_items": total_items,
            "total_qty": total_qty,
            "total_cost": total_cost,
            "zero_items": zero_items,
            "deficit_items": deficit_items,
        }

    def rebuild_suppliers(self):
        sup_map = {}
        for r in self.receipts:
            s = r["supplier"]
            if s not in sup_map:
                sup_map[s] = {"deliveries": 0, "cost": 0.0, "materials": set()}
            sup_map[s]["deliveries"] += 1
            sup_map[s]["cost"] += r["total"]
            sup_map[s]["materials"].add(r["material_name"])

        self.suppliers.clear()
        for s, info in sorted(sup_map.items()):
            self.suppliers[s] = {
                "supplier": s,
                "deliveries_count": info["deliveries"],
                "total_cost": round(info["cost"], 2),
                "materials_list": ", ".join(sorted(info["materials"])),
            }

    def movement_report(self, sku, date_from, date_to):
        if sku not in self.materials:
            raise ValueError("Выберите материал для формирования отчёта.")
        d1 = self._validate_date(date_from)
        d2 = self._validate_date(date_to)
        if d1 > d2:
            raise ValueError("Начальная дата не может быть позже конечной.")

        mat_ops = [op for op in self.operations if op["sku"] == sku]
        # Начальный остаток на начало периода d1
        before_ops = [op for op in mat_ops if op["date"] < d1]
        if before_ops:
            start_bal = before_ops[-1]["new_balance"]
        else:
            # Если операций до d1 не было, восстанавливаем из первой операции >= d1 или текущего остатка
            in_and_after = [op for op in mat_ops if op["date"] >= d1]
            if in_and_after:
                first = in_and_after[0]
                start_bal = round(first["new_balance"] - first["quantity"], 4)
            else:
                start_bal = self.materials[sku]["quantity"]

        period_ops = [op for op in mat_ops if d1 <= op["date"] <= d2]
        incoming = 0.0
        issued = 0.0
        written_off = 0.0
        adjustments = 0.0

        for op in period_ops:
            t = op["op_type"]
            q = op["quantity"]
            if t == "Поступление":
                incoming += q
            elif t == "Возврат":
                incoming += q
            elif t == "Выдача":
                issued += abs(q)
            elif t == "Списание":
                written_off += abs(q)
            elif t == "Инвентаризационная корректировка":
                adjustments += q

        end_bal = round(start_bal + incoming - issued - written_off + adjustments, 4)
        return {
            "sku": sku,
            "material_name": self.materials[sku]["name"],
            "unit": self.materials[sku]["unit"],
            "date_from": d1,
            "date_to": d2,
            "start_balance": round(start_bal, 4),
            "incoming": round(incoming, 4),
            "issued": round(issued, 4),
            "written_off": round(written_off, 4),
            "adjustments": round(adjustments, 4),
            "end_balance": end_bal,
            "operations": period_ops,
        }


class ProcurementWindow(tk.Toplevel):
    """Отдельное окно списка закупок дефицитных материалов."""

    def __init__(self, parent, core: WarehouseCore):
        super().__init__(parent)
        self.core = core
        self.title("Список закупки (дефицитные позиции)")
        self.geometry("920x460")
        self.minsize(820, 380)

        top = ttk.Frame(self, padding=10)
        top.pack(fill=tk.X)
        ttk.Label(
            top,
            text="Материалы с остатком ниже или равным минимальному (Формула: Плановый запас − Текущий остаток)",
            font=("Segoe UI", 10, "bold"),
        ).pack(side=tk.LEFT)
        ttk.Button(top, text="Экспорт списка в CSV", command=self.export_csv).pack(side=tk.RIGHT)

        cols = ("sku", "name", "unit", "current", "min_stock", "planned", "to_order", "price", "order_cost")
        self.tree = ttk.Treeview(self, columns=cols, show="headings")
        headers = {
            "sku": "Артикул",
            "name": "Наименование",
            "unit": "Ед.",
            "current": "Текущий ост.",
            "min_stock": "Минимум",
            "planned": "Плановый запас",
            "to_order": "К закупке",
            "price": "Цена, ₽",
            "order_cost": "Сумма закупки, ₽",
        }
        widths = {
            "sku": 85, "name": 210, "unit": 50, "current": 95,
            "min_stock": 85, "planned": 105, "to_order": 90, "price": 85, "order_cost": 115
        }
        for c in cols:
            self.tree.heading(c, text=headers[c])
            self.tree.column(c, width=widths[c], anchor=tk.E if c not in ("sku", "name", "unit") else tk.W)

        vsb = ttk.Scrollbar(self, orient=tk.VERTICAL, command=self.tree.yview)
        hsb = ttk.Scrollbar(self, orient=tk.HORIZONTAL, command=self.tree.xview)
        self.tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)

        self.tree.pack(fill=tk.BOTH, expand=True, padx=10)
        vsb.place(relx=0.985, rely=0.11, relheight=0.76)
        hsb.pack(fill=tk.X, padx=10)

        self.lbl_total = ttk.Label(self, text="", font=("Segoe UI", 10, "bold"), padding=10)
        self.lbl_total.pack(fill=tk.X)

        self.populate()

    def populate(self):
        for item in self.tree.get_children():
            self.tree.delete(item)
        deficits = self.core.get_deficit_materials()
        total_sum = 0.0
        for d in deficits:
            total_sum += d["order_cost"]
            self.tree.insert("", tk.END, values=(
                d["sku"], d["name"], d["unit"], d["quantity"],
                d["min_stock"], d["planned"], d["to_order"],
                f"{d['price']:.2f}", f"{d['order_cost']:.2f}"
            ))
        self.lbl_total.config(
            text=f"Позиций к закупке: {len(deficits)} | Общая расчётная стоимость закупки: {total_sum:,.2f} ₽"
        )

    def export_csv(self):
        deficits = self.core.get_deficit_materials()
        if not deficits:
            messagebox.showinfo("Информация", "Дефицитных позиций нет.", parent=self)
            return
        path = filedialog.asksaveasfilename(
            parent=self,
            defaultextension=".csv",
            filetypes=[("CSV файлы", "*.csv")],
            initialfile=f"procurement_{datetime.now().strftime('%Y%m%d')}.csv",
        )
        if not path:
            return
        with open(path, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(["Артикул", "Наименование", "Ед.", "Текущий остаток", "Минимум", "Плановый запас", "К закупке", "Цена", "Сумма"])
            for d in deficits:
                w.writerow([d["sku"], d["name"], d["unit"], d["quantity"], d["min_stock"], d["planned"], d["to_order"], d["price"], d["order_cost"]])
        messagebox.showinfo("Готово", f"Список закупки сохранён в файл:\n{path}", parent=self)


class WarehouseApp(tk.Tk):
    """Главное графическое приложение склада строительных материалов."""

    def __init__(self, core: WarehouseCore = None):
        super().__init__()
        self.core = core or WarehouseCore()
        self.core.load_all()

        self.title("Склад строительных материалов — Система складского учёта")
        self.geometry("1260x780")
        self.minsize(1050, 720)

        self.selected_edit_sku = None
        self.sort_state = {}

        self._setup_styles()
        self._build_top_bar()
        self._build_notebook()
        self.refresh_all_views()

        if self.core.load_warnings:
            messagebox.showwarning(
                "Предупреждения при загрузке данных",
                "Обнаружены проблемы при чтении файлов:\n\n" + "\n".join(self.core.load_warnings[:10]),
            )
        self._check_deficit_alert(initial=True)

    def _setup_styles(self):
        style = ttk.Style(self)
        if "clam" in style.theme_names():
            style.theme_use("clam")
        style.configure("Treeview", rowheight=25, font=("Segoe UI", 9))
        style.configure("Treeview.Heading", font=("Segoe UI", 9, "bold"))
        style.configure("Alert.TLabel", foreground="#B00020", font=("Segoe UI", 9, "bold"))
        style.configure("Ok.TLabel", foreground="#1B5E20", font=("Segoe UI", 9, "bold"))

    def _build_top_bar(self):
        bar = ttk.Frame(self, padding=(10, 6))
        bar.pack(fill=tk.X)

        ttk.Label(bar, text="СКЛАД СТРОИТЕЛЬНЫХ МАТЕРИАЛОВ", font=("Segoe UI", 13, "bold")).pack(side=tk.LEFT)

        ttk.Button(bar, text="Список закупки", command=self.open_procurement_window).pack(side=tk.RIGHT, padx=4)
        ttk.Button(bar, text="Резервная копия", command=self.make_backup).pack(side=tk.RIGHT, padx=4)
        ttk.Button(bar, text="Сохранить данные", command=self.manual_save).pack(side=tk.RIGHT, padx=4)

        self.lbl_deficit_banner = ttk.Label(bar, text="", style="Alert.TLabel")
        self.lbl_deficit_banner.pack(side=tk.RIGHT, padx=15)

    def _build_notebook(self):
        self.nb = ttk.Notebook(self)
        self.nb.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0, 8))

        self.tab_materials = ttk.Frame(self.nb)
        self.tab_receipts = ttk.Frame(self.nb)
        self.tab_issues = ttk.Frame(self.nb)
        self.tab_stock = ttk.Frame(self.nb)
        self.tab_search = ttk.Frame(self.nb)
        self.tab_reports = ttk.Frame(self.nb)

        self.nb.add(self.tab_materials, text="1. Материалы")
        self.nb.add(self.tab_receipts, text="2. Поступление")
        self.nb.add(self.tab_issues, text="3. Выдача и списание")
        self.nb.add(self.tab_stock, text="4. Остатки и инвентаризация")
        self.nb.add(self.tab_search, text="5. Поиск и фильтрация")
        self.nb.add(self.tab_reports, text="6. Отчётность и журнал")

        self._init_tab_materials()
        self._init_tab_receipts()
        self._init_tab_issues()
        self._init_tab_stock()
        self._init_tab_search()
        self._init_tab_reports()

    # =========================================================================
    # ВКЛАДКА 1: МАТЕРИАЛЫ
    # =========================================================================
    def _init_tab_materials(self):
        form = ttk.LabelFrame(self.tab_materials, text="Карточка строительного материала", padding=10)
        form.pack(fill=tk.X, padx=8, pady=6)

        self.var_sku = tk.StringVar()
        self.var_name = tk.StringVar()
        self.var_cat = tk.StringVar(value=CATEGORIES[0])
        self.var_manuf = tk.StringVar()
        self.var_unit = tk.StringVar(value=UNITS[0])
        self.var_price = tk.StringVar()
        self.var_qty = tk.StringVar(value="0")
        self.var_min = tk.StringVar(value="5")
        self.var_plan = tk.StringVar(value="20")
        self.var_loc = tk.StringVar()

        fields_row1 = [
            ("Артикул*:", ttk.Entry(form, textvariable=self.var_sku, width=14)),
            ("Наименование*:", ttk.Entry(form, textvariable=self.var_name, width=28)),
            ("Категория*:", ttk.Combobox(form, textvariable=self.var_cat, values=CATEGORIES, state="readonly", width=18)),
            ("Производитель*:", ttk.Entry(form, textvariable=self.var_manuf, width=18)),
            ("Единица*:", ttk.Combobox(form, textvariable=self.var_unit, values=UNITS, state="readonly", width=8)),
        ]
        for col_i, (lbl, widget) in enumerate(fields_row1):
            ttk.Label(form, text=lbl).grid(row=0, column=col_i * 2, sticky=tk.W, padx=(4, 2), pady=3)
            widget.grid(row=0, column=col_i * 2 + 1, sticky=tk.W, padx=(0, 8), pady=3)

        fields_row2 = [
            ("Цена, ₽*:", ttk.Entry(form, textvariable=self.var_price, width=12)),
            ("Количество*:", ttk.Entry(form, textvariable=self.var_qty, width=12)),
            ("Минимум*:", ttk.Entry(form, textvariable=self.var_min, width=12)),
            ("Плановый запас:", ttk.Entry(form, textvariable=self.var_plan, width=12)),
            ("Место хранения*:", ttk.Entry(form, textvariable=self.var_loc, width=22)),
        ]
        for col_i, (lbl, widget) in enumerate(fields_row2):
            ttk.Label(form, text=lbl).grid(row=1, column=col_i * 2, sticky=tk.W, padx=(4, 2), pady=3)
            widget.grid(row=1, column=col_i * 2 + 1, sticky=tk.W, padx=(0, 8), pady=3)

        btns = ttk.Frame(form)
        btns.grid(row=2, column=0, columnspan=10, sticky=tk.W, pady=(8, 2))
        ttk.Button(btns, text="Добавить материал", command=self.on_add_material).pack(side=tk.LEFT, padx=4)
        ttk.Button(btns, text="Сохранить изменения", command=self.on_update_material).pack(side=tk.LEFT, padx=4)
        ttk.Button(btns, text="Удалить выбранный", command=self.on_delete_material).pack(side=tk.LEFT, padx=4)
        ttk.Button(btns, text="Очистить форму", command=self.clear_material_form).pack(side=tk.LEFT, padx=4)

        # Таблица материалов
        tbl_frame = ttk.Frame(self.tab_materials)
        tbl_frame.pack(fill=tk.BOTH, expand=True, padx=8, pady=4)

        cols = ("sku", "name", "category", "manufacturer", "unit", "price", "quantity", "min_stock", "location", "total_cost")
        self.tree_materials = ttk.Treeview(tbl_frame, columns=cols, show="headings")
        headings = {
            "sku": "Артикул",
            "name": "Название",
            "category": "Категория",
            "manufacturer": "Производитель",
            "unit": "Ед.",
            "price": "Цена, ₽",
            "quantity": "Количество",
            "min_stock": "Минимум",
            "location": "Место хранения",
            "total_cost": "Стоимость остатка, ₽",
        }
        widths = {
            "sku": 85, "name": 210, "category": 120, "manufacturer": 130,
            "unit": 55, "price": 85, "quantity": 90, "min_stock": 80,
            "location": 120, "total_cost": 140
        }
        for c in cols:
            self.tree_materials.heading(c, text=headings[c])
            self.tree_materials.column(c, width=widths[c], anchor=tk.E if c in ("price", "quantity", "min_stock", "total_cost") else tk.W)

        self.tree_materials.tag_configure("deficit", background="#FFCDD2", foreground="#8B0000")

        vsb = ttk.Scrollbar(tbl_frame, orient=tk.VERTICAL, command=self.tree_materials.yview)
        hsb = ttk.Scrollbar(tbl_frame, orient=tk.HORIZONTAL, command=self.tree_materials.xview)
        self.tree_materials.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)

        self.tree_materials.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")
        tbl_frame.rowconfigure(0, weight=1)
        tbl_frame.columnconfigure(0, weight=1)

        self.tree_materials.bind("<<TreeviewSelect>>", self.on_select_material)

    def clear_material_form(self):
        self.selected_edit_sku = None
        self.var_sku.set("")
        self.var_name.set("")
        self.var_cat.set(CATEGORIES[0])
        self.var_manuf.set("")
        self.var_unit.set(UNITS[0])
        self.var_price.set("")
        self.var_qty.set("0")
        self.var_min.set("5")
        self.var_plan.set("20")
        self.var_loc.set("")

    def on_select_material(self, _event=None):
        sel = self.tree_materials.selection()
        if not sel:
            return
        vals = self.tree_materials.item(sel[0], "values")
        sku = str(vals[0])
        mat = self.core.materials.get(sku)
        if not mat:
            return
        self.selected_edit_sku = sku
        self.var_sku.set(mat["sku"])
        self.var_name.set(mat["name"])
        self.var_cat.set(mat["category"])
        self.var_manuf.set(mat["manufacturer"])
        self.var_unit.set(mat["unit"])
        self.var_price.set(str(mat["price"]))
        self.var_qty.set(str(mat["quantity"]))
        self.var_min.set(str(mat["min_stock"]))
        self.var_plan.set(str(mat.get("planned_stock", mat["min_stock"] * 2)))
        self.var_loc.set(mat["location"])

    def on_add_material(self):
        try:
            self.core.add_material(
                sku=self.var_sku.get(),
                name=self.var_name.get(),
                category=self.var_cat.get(),
                manufacturer=self.var_manuf.get(),
                unit=self.var_unit.get(),
                price=self.var_price.get(),
                quantity=self.var_qty.get(),
                min_stock=self.var_min.get(),
                location=self.var_loc.get(),
                planned_stock=self.var_plan.get(),
            )
            self.clear_material_form()
            self.refresh_all_views()
            self._check_deficit_alert()
            messagebox.showinfo("Успех", "Материал успешно добавлен в каталог.")
        except Exception as e:
            messagebox.showerror("Ошибка добавления", str(e))

    def on_update_material(self):
        if not self.selected_edit_sku:
            messagebox.showwarning("Внимание", "Выберите материал в таблице для редактирования.")
            return
        try:
            self.core.update_material(
                orig_sku=self.selected_edit_sku,
                sku=self.var_sku.get(),
                name=self.var_name.get(),
                category=self.var_cat.get(),
                manufacturer=self.var_manuf.get(),
                unit=self.var_unit.get(),
                price=self.var_price.get(),
                quantity=self.var_qty.get(),
                min_stock=self.var_min.get(),
                location=self.var_loc.get(),
                planned_stock=self.var_plan.get(),
            )
            self.clear_material_form()
            self.refresh_all_views()
            self._check_deficit_alert()
            messagebox.showinfo("Успех", "Изменения сохранены.")
        except Exception as e:
            messagebox.showerror("Ошибка редактирования", str(e))

    def on_delete_material(self):
        sel = self.tree_materials.selection()
        if not sel:
            messagebox.showwarning("Внимание", "Выберите материал в таблице для удаления.")
            return
        sku = str(self.tree_materials.item(sel[0], "values")[0])
        mat = self.core.materials.get(sku)
        if not mat:
            return
        if mat["quantity"] > 0:
            messagebox.showerror(
                "Запрет удаления",
                f"Нельзя удалить «{mat['name']}» ({sku}): остаток на складе {mat['quantity']} {mat['unit']}.",
            )
            return
        if not messagebox.askyesno("Подтверждение удаления", f"Удалить материал «{mat['name']}» ({sku})?"):
            return
        try:
            self.core.delete_material(sku)
            self.clear_material_form()
            self.refresh_all_views()
            messagebox.showinfo("Удалено", "Материал удалён из каталога.")
        except Exception as e:
            messagebox.showerror("Ошибка", str(e))

    # =========================================================================
    # ВКЛАДКА 2: ПОСТУПЛЕНИЕ
    # =========================================================================
    def _init_tab_receipts(self):
        form = ttk.LabelFrame(self.tab_receipts, text="Приходная накладная", padding=10)
        form.pack(fill=tk.X, padx=8, pady=6)

        self.var_rec_no = tk.StringVar(value=self.core.next_receipt_number())
        self.var_rec_date = tk.StringVar(value=datetime.now().strftime("%Y-%m-%d"))
        self.var_rec_supplier = tk.StringVar()
        self.var_rec_mat = tk.StringVar()
        self.var_rec_qty = tk.StringVar()
        self.var_rec_price = tk.StringVar()
        self.var_rec_resp = tk.StringVar()

        ttk.Label(form, text="Номер накладной:").grid(row=0, column=0, sticky=tk.W, padx=4, pady=3)
        ttk.Entry(form, textvariable=self.var_rec_no, width=14, state="readonly").grid(row=0, column=1, sticky=tk.W, padx=4, pady=3)

        ttk.Label(form, text="Дата (ГГГГ-ММ-ДД):").grid(row=0, column=2, sticky=tk.W, padx=4, pady=3)
        ttk.Entry(form, textvariable=self.var_rec_date, width=14).grid(row=0, column=3, sticky=tk.W, padx=4, pady=3)

        ttk.Label(form, text="Поставщик*:").grid(row=0, column=4, sticky=tk.W, padx=4, pady=3)
        ttk.Entry(form, textvariable=self.var_rec_supplier, width=24).grid(row=0, column=5, sticky=tk.W, padx=4, pady=3)

        ttk.Label(form, text="Ответственное лицо*:").grid(row=0, column=6, sticky=tk.W, padx=4, pady=3)
        ttk.Entry(form, textvariable=self.var_rec_resp, width=20).grid(row=0, column=7, sticky=tk.W, padx=4, pady=3)

        ttk.Label(form, text="Материал*:").grid(row=1, column=0, sticky=tk.W, padx=4, pady=3)
        self.cb_rec_mat = ttk.Combobox(form, textvariable=self.var_rec_mat, state="readonly", width=36)
        self.cb_rec_mat.grid(row=1, column=1, columnspan=3, sticky=tk.W, padx=4, pady=3)
        self.cb_rec_mat.bind("<<ComboboxSelected>>", self._on_rec_mat_selected)

        ttk.Label(form, text="Количество*:").grid(row=1, column=4, sticky=tk.W, padx=4, pady=3)
        ttk.Entry(form, textvariable=self.var_rec_qty, width=14).grid(row=1, column=5, sticky=tk.W, padx=4, pady=3)

        ttk.Label(form, text="Закупочная цена, ₽*:").grid(row=1, column=6, sticky=tk.W, padx=4, pady=3)
        ttk.Entry(form, textvariable=self.var_rec_price, width=14).grid(row=1, column=7, sticky=tk.W, padx=4, pady=3)

        ttk.Button(form, text="Оформить поступление", command=self.on_register_receipt).grid(
            row=2, column=0, columnspan=3, sticky=tk.W, padx=4, pady=(8, 2)
        )

        # Журнал поступлений
        tbl_frame = ttk.LabelFrame(self.tab_receipts, text="Журнал поступлений", padding=6)
        tbl_frame.pack(fill=tk.BOTH, expand=True, padx=8, pady=4)

        cols = ("doc_no", "date", "supplier", "material", "quantity", "price", "total", "responsible")
        self.tree_receipts = ttk.Treeview(tbl_frame, columns=cols, show="headings")
        headings = {
            "doc_no": "Накладная",
            "date": "Дата",
            "supplier": "Поставщик",
            "material": "Материал",
            "quantity": "Количество",
            "price": "Цена, ₽",
            "total": "Сумма, ₽",
            "responsible": "Ответственное лицо",
        }
        widths = {
            "doc_no": 100, "date": 95, "supplier": 180, "material": 230,
            "quantity": 95, "price": 95, "total": 115, "responsible": 160
        }
        for c in cols:
            self.tree_receipts.heading(c, text=headings[c])
            self.tree_receipts.column(c, width=widths[c], anchor=tk.E if c in ("quantity", "price", "total") else tk.W)

        vsb = ttk.Scrollbar(tbl_frame, orient=tk.VERTICAL, command=self.tree_receipts.yview)
        hsb = ttk.Scrollbar(tbl_frame, orient=tk.HORIZONTAL, command=self.tree_receipts.xview)
        self.tree_receipts.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)

        self.tree_receipts.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")
        tbl_frame.rowconfigure(0, weight=1)
        tbl_frame.columnconfigure(0, weight=1)

    def _on_rec_mat_selected(self, _event=None):
        sku = self._extract_sku(self.var_rec_mat.get())
        if sku and sku in self.core.materials:
            self.var_rec_price.set(str(self.core.materials[sku]["price"]))

    def on_register_receipt(self):
        sku = self._extract_sku(self.var_rec_mat.get())
        if not sku or sku not in self.core.materials:
            messagebox.showerror("Ошибка", "Выберите материал из списка.")
            return
        try:
            new_price = self.core.parse_non_negative_float(self.var_rec_price.get(), "Закупочная цена", allow_zero=False)
            old_price = self.core.materials[sku]["price"]
            update_price = False
            if abs(new_price - old_price) > 1e-6:
                update_price = messagebox.askyesno(
                    "Изменение учётной цены",
                    f"Закупочная цена ({new_price:.2f} ₽) отличается от текущей цены в каталоге ({old_price:.2f} ₽).\n"
                    f"Обновить цену материала в каталоге?",
                )
            rec = self.core.register_receipt(
                doc_no=self.var_rec_no.get(),
                date_str=self.var_rec_date.get(),
                supplier=self.var_rec_supplier.get(),
                sku=sku,
                quantity=self.var_rec_qty.get(),
                purchase_price=new_price,
                responsible=self.var_rec_resp.get(),
                update_catalog_price=update_price,
            )
            self.var_rec_no.set(self.core.next_receipt_number())
            self.var_rec_qty.set("")
            self.refresh_all_views()
            messagebox.showinfo("Поступление оформлено", f"Накладная {rec['doc_no']} проведена на сумму {rec['total']:.2f} ₽.")
        except Exception as e:
            messagebox.showerror("Ошибка поступления", str(e))

    # =========================================================================
    # ВКЛАДКА 3: ВЫДАЧА И СПИСАНИЕ
    # =========================================================================
    def _init_tab_issues(self):
        form = ttk.LabelFrame(self.tab_issues, text="Документ выдачи / списания / возврата", padding=10)
        form.pack(fill=tk.X, padx=8, pady=6)

        self.var_iss_no = tk.StringVar(value=self.core.next_issue_number())
        self.var_iss_date = tk.StringVar(value=datetime.now().strftime("%Y-%m-%d"))
        self.var_iss_type = tk.StringVar(value="Выдача")
        self.var_iss_recip = tk.StringVar()
        self.var_iss_obj = tk.StringVar()
        self.var_iss_mat = tk.StringVar()
        self.var_iss_qty = tk.StringVar()
        self.var_iss_purpose = tk.StringVar()
        self.var_iss_resp = tk.StringVar()

        ttk.Label(form, text="Номер:").grid(row=0, column=0, sticky=tk.W, padx=4, pady=3)
        ttk.Entry(form, textvariable=self.var_iss_no, width=13, state="readonly").grid(row=0, column=1, sticky=tk.W, padx=4, pady=3)

        ttk.Label(form, text="Дата:").grid(row=0, column=2, sticky=tk.W, padx=4, pady=3)
        ttk.Entry(form, textvariable=self.var_iss_date, width=13).grid(row=0, column=3, sticky=tk.W, padx=4, pady=3)

        ttk.Label(form, text="Вид операции:").grid(row=0, column=4, sticky=tk.W, padx=4, pady=3)
        ttk.Combobox(
            form, textvariable=self.var_iss_type, values=["Выдача", "Списание", "Возврат"], state="readonly", width=13
        ).grid(row=0, column=5, sticky=tk.W, padx=4, pady=3)

        ttk.Label(form, text="Получатель*:").grid(row=0, column=6, sticky=tk.W, padx=4, pady=3)
        ttk.Entry(form, textvariable=self.var_iss_recip, width=20).grid(row=0, column=7, sticky=tk.W, padx=4, pady=3)

        ttk.Label(form, text="Объект*:").grid(row=1, column=0, sticky=tk.W, padx=4, pady=3)
        ttk.Entry(form, textvariable=self.var_iss_obj, width=22).grid(row=1, column=1, columnspan=2, sticky=tk.W, padx=4, pady=3)

        ttk.Label(form, text="Материал*:").grid(row=1, column=3, sticky=tk.W, padx=4, pady=3)
        self.cb_iss_mat = ttk.Combobox(form, textvariable=self.var_iss_mat, state="readonly", width=34)
        self.cb_iss_mat.grid(row=1, column=4, columnspan=2, sticky=tk.W, padx=4, pady=3)

        ttk.Label(form, text="Количество*:").grid(row=1, column=6, sticky=tk.W, padx=4, pady=3)
        ttk.Entry(form, textvariable=self.var_iss_qty, width=14).grid(row=1, column=7, sticky=tk.W, padx=4, pady=3)

        ttk.Label(form, text="Назначение*:").grid(row=2, column=0, sticky=tk.W, padx=4, pady=3)
        ttk.Entry(form, textvariable=self.var_iss_purpose, width=34).grid(row=2, column=1, columnspan=3, sticky=tk.W, padx=4, pady=3)

        ttk.Label(form, text="Ответственное лицо*:").grid(row=2, column=4, sticky=tk.W, padx=4, pady=3)
        ttk.Entry(form, textvariable=self.var_iss_resp, width=22).grid(row=2, column=5, columnspan=2, sticky=tk.W, padx=4, pady=3)

        ttk.Button(form, text="Провести операцию", command=self.on_register_issue).grid(
            row=2, column=7, sticky=tk.E, padx=4, pady=3
        )

        # Журнал выдачи
        tbl_frame = ttk.LabelFrame(self.tab_issues, text="Журнал выдачи и списания материалов", padding=6)
        tbl_frame.pack(fill=tk.BOTH, expand=True, padx=8, pady=4)

        cols = ("doc_no", "date", "op_type", "recipient", "project_obj", "material", "quantity", "purpose", "responsible")
        self.tree_issues = ttk.Treeview(tbl_frame, columns=cols, show="headings")
        headings = {
            "doc_no": "Номер",
            "date": "Дата",
            "op_type": "Операция",
            "recipient": "Получатель",
            "project_obj": "Объект",
            "material": "Материал",
            "quantity": "Кол-во",
            "purpose": "Назначение",
            "responsible": "Ответственный",
        }
        widths = {
            "doc_no": 90, "date": 90, "op_type": 90, "recipient": 135,
            "project_obj": 140, "material": 200, "quantity": 80, "purpose": 160, "responsible": 135
        }
        for c in cols:
            self.tree_issues.heading(c, text=headings[c])
            self.tree_issues.column(c, width=widths[c], anchor=tk.E if c == "quantity" else tk.W)

        vsb = ttk.Scrollbar(tbl_frame, orient=tk.VERTICAL, command=self.tree_issues.yview)
        hsb = ttk.Scrollbar(tbl_frame, orient=tk.HORIZONTAL, command=self.tree_issues.xview)
        self.tree_issues.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)

        self.tree_issues.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")
        tbl_frame.rowconfigure(0, weight=1)
        tbl_frame.columnconfigure(0, weight=1)

    def on_register_issue(self):
        sku = self._extract_sku(self.var_iss_mat.get())
        if not sku or sku not in self.core.materials:
            messagebox.showerror("Ошибка", "Выберите материал из списка.")
            return
        try:
            rec = self.core.register_issue(
                doc_no=self.var_iss_no.get(),
                date_str=self.var_iss_date.get(),
                op_type=self.var_iss_type.get(),
                recipient=self.var_iss_recip.get(),
                project_obj=self.var_iss_obj.get(),
                sku=sku,
                quantity=self.var_iss_qty.get(),
                purpose=self.var_iss_purpose.get(),
                responsible=self.var_iss_resp.get(),
            )
            self.var_iss_no.set(self.core.next_issue_number())
            self.var_iss_qty.set("")
            self.refresh_all_views()
            self._check_deficit_alert()
            messagebox.showinfo("Операция выполнена", f"Документ {rec['doc_no']} ({rec['op_type']}) успешно зарегистрирован.")
        except Exception as e:
            messagebox.showerror("Ошибка операции", str(e))

    # =========================================================================
    # ВКЛАДКА 4: ОСТАТКИ И ИНВЕНТАРИЗАЦИЯ
    # =========================================================================
    def _init_tab_stock(self):
        # Статистика склада
        stat_frame = ttk.LabelFrame(self.tab_stock, text="Сводная статистика склада", padding=10)
        stat_frame.pack(fill=tk.X, padx=8, pady=6)

        self.lbl_stat_items = ttk.Label(stat_frame, text="Наименований: 0", font=("Segoe UI", 10, "bold"))
        self.lbl_stat_qty = ttk.Label(stat_frame, text="Суммарное количество: 0", font=("Segoe UI", 10, "bold"))
        self.lbl_stat_cost = ttk.Label(stat_frame, text="Общая стоимость: 0.00 ₽", font=("Segoe UI", 10, "bold"))
        self.lbl_stat_zero = ttk.Label(stat_frame, text="Отсутствующие (0): 0", font=("Segoe UI", 10, "bold"))
        self.lbl_stat_def = ttk.Label(stat_frame, text="Дефицит (≤ мин.): 0", style="Alert.TLabel")

        self.lbl_stat_items.pack(side=tk.LEFT, padx=14)
        self.lbl_stat_qty.pack(side=tk.LEFT, padx=14)
        self.lbl_stat_cost.pack(side=tk.LEFT, padx=14)
        self.lbl_stat_zero.pack(side=tk.LEFT, padx=14)
        self.lbl_stat_def.pack(side=tk.LEFT, padx=14)

        # Панель инвентаризации
        inv_frame = ttk.LabelFrame(self.tab_stock, text="Проведение инвентаризации (сверка фактического и учётного остатка)", padding=10)
        inv_frame.pack(fill=tk.X, padx=8, pady=4)

        self.var_inv_mat = tk.StringVar()
        self.var_inv_book = tk.StringVar(value="—")
        self.var_inv_fact = tk.StringVar()
        self.var_inv_resp = tk.StringVar()
        self.var_inv_basis = tk.StringVar(value="Плановая инвентаризация")

        ttk.Label(inv_frame, text="Материал:").grid(row=0, column=0, sticky=tk.W, padx=4, pady=3)
        self.cb_inv_mat = ttk.Combobox(inv_frame, textvariable=self.var_inv_mat, state="readonly", width=34)
        self.cb_inv_mat.grid(row=0, column=1, sticky=tk.W, padx=4, pady=3)
        self.cb_inv_mat.bind("<<ComboboxSelected>>", self._on_inv_mat_selected)

        ttk.Label(inv_frame, text="Учётный остаток:").grid(row=0, column=2, sticky=tk.W, padx=4, pady=3)
        ttk.Label(inv_frame, textvariable=self.var_inv_book, font=("Segoe UI", 9, "bold"), width=12).grid(row=0, column=3, sticky=tk.W, padx=4, pady=3)

        ttk.Label(inv_frame, text="Фактический остаток*:").grid(row=0, column=4, sticky=tk.W, padx=4, pady=3)
        ttk.Entry(inv_frame, textvariable=self.var_inv_fact, width=12).grid(row=0, column=5, sticky=tk.W, padx=4, pady=3)

        ttk.Label(inv_frame, text="Ответственный*:").grid(row=1, column=0, sticky=tk.W, padx=4, pady=3)
        ttk.Entry(inv_frame, textvariable=self.var_inv_resp, width=24).grid(row=1, column=1, sticky=tk.W, padx=4, pady=3)

        ttk.Label(inv_frame, text="Основание:").grid(row=1, column=2, sticky=tk.W, padx=4, pady=3)
        ttk.Entry(inv_frame, textvariable=self.var_inv_basis, width=30).grid(row=1, column=3, columnspan=2, sticky=tk.W, padx=4, pady=3)

        ttk.Button(inv_frame, text="Сохранить результат инвентаризации", command=self.on_run_inventory).grid(
            row=1, column=5, sticky=tk.E, padx=4, pady=3
        )

        # Таблица контроля остатков
        tbl_frame = ttk.LabelFrame(self.tab_stock, text="Контроль минимальных и плановых остатков", padding=6)
        tbl_frame.pack(fill=tk.BOTH, expand=True, padx=8, pady=4)

        cols = ("sku", "name", "unit", "quantity", "min_stock", "planned", "to_order", "status", "location")
        self.tree_stock = ttk.Treeview(tbl_frame, columns=cols, show="headings")
        headings = {
            "sku": "Артикул",
            "name": "Наименование",
            "unit": "Ед.",
            "quantity": "Текущий остаток",
            "min_stock": "Минимум",
            "planned": "Плановый запас",
            "to_order": "К закупке",
            "status": "Статус",
            "location": "Место хранения",
        }
        widths = {
            "sku": 90, "name": 240, "unit": 55, "quantity": 115,
            "min_stock": 95, "planned": 115, "to_order": 95, "status": 135, "location": 140
        }
        for c in cols:
            self.tree_stock.heading(c, text=headings[c])
            self.tree_stock.column(c, width=widths[c], anchor=tk.E if c in ("quantity", "min_stock", "planned", "to_order") else tk.W)

        self.tree_stock.tag_configure("deficit", background="#FFCDD2", foreground="#8B0000")
        self.tree_stock.tag_configure("ok", background="#E8F5E9")

        vsb = ttk.Scrollbar(tbl_frame, orient=tk.VERTICAL, command=self.tree_stock.yview)
        hsb = ttk.Scrollbar(tbl_frame, orient=tk.HORIZONTAL, command=self.tree_stock.xview)
        self.tree_stock.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)

        self.tree_stock.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")
        tbl_frame.rowconfigure(0, weight=1)
        tbl_frame.columnconfigure(0, weight=1)

    def _on_inv_mat_selected(self, _event=None):
        sku = self._extract_sku(self.var_inv_mat.get())
        if sku and sku in self.core.materials:
            m = self.core.materials[sku]
            self.var_inv_book.set(f"{m['quantity']} {m['unit']}")
            self.var_inv_fact.set(str(m["quantity"]))

    def on_run_inventory(self):
        sku = self._extract_sku(self.var_inv_mat.get())
        if not sku or sku not in self.core.materials:
            messagebox.showerror("Ошибка", "Выберите материал для инвентаризации.")
            return
        try:
            book, fact, diff = self.core.run_inventory_adjustment(
                sku=sku,
                fact_qty_str=self.var_inv_fact.get(),
                responsible=self.var_inv_resp.get(),
                basis=self.var_inv_basis.get(),
            )
            self.refresh_all_views()
            self._check_deficit_alert()
            if diff > 0:
                msg = f"Выявлен излишек: +{diff}. Остаток обновлён до {fact}."
            elif diff < 0:
                msg = f"Выявлена недостача: {diff}. Остаток обновлён до {fact}."
            else:
                msg = f"Расхождений не выявлено. Остаток подтверждён ({fact})."
            messagebox.showinfo("Результат инвентаризации", msg)
        except Exception as e:
            messagebox.showerror("Ошибка инвентаризации", str(e))

    # =========================================================================
    # ВКЛАДКА 5: ПОИСК И ФИЛЬТРАЦИЯ
    # =========================================================================
    def _init_tab_search(self):
        panel = ttk.LabelFrame(self.tab_search, text="Поиск, фильтрация и сортировка каталога", padding=10)
        panel.pack(fill=tk.X, padx=8, pady=6)

        self.var_q = tk.StringVar()
        self.var_f_cat = tk.StringVar(value="Все")
        self.var_f_unit = tk.StringVar(value="Все")
        self.var_f_avail = tk.StringVar(value="Все")
        self.var_f_manuf = tk.StringVar(value="Все")
        self.var_f_loc = tk.StringVar(value="Все")
        self.var_sort_by = tk.StringVar(value="По названию (А-Я)")

        ttk.Label(panel, text="Поиск (артикул / название / производитель / место):").grid(row=0, column=0, columnspan=2, sticky=tk.W, padx=4, pady=3)
        ent_q = ttk.Entry(panel, textvariable=self.var_q, width=36)
        ent_q.grid(row=0, column=2, columnspan=2, sticky=tk.W, padx=4, pady=3)
        ent_q.bind("<KeyRelease>", lambda _e: self.apply_search_filters())

        ttk.Label(panel, text="Сортировка:").grid(row=0, column=4, sticky=tk.W, padx=4, pady=3)
        cb_sort = ttk.Combobox(
            panel,
            textvariable=self.var_sort_by,
            values=[
                "По названию (А-Я)",
                "По цене (возр.)",
                "По цене (убыв.)",
                "По количеству (возр.)",
                "По количеству (убыв.)",
                "По стоимости (убыв.)",
                "По минимуму (убыв.)",
            ],
            state="readonly",
            width=22,
        )
        cb_sort.grid(row=0, column=5, sticky=tk.W, padx=4, pady=3)
        cb_sort.bind("<<ComboboxSelected>>", lambda _e: self.apply_search_filters())

        ttk.Button(panel, text="Показать все (сброс)", command=self.reset_search_filters).grid(row=0, column=6, padx=8, pady=3)

        # Строка 2 фильтров
        ttk.Label(panel, text="Категория:").grid(row=1, column=0, sticky=tk.W, padx=4, pady=3)
        self.cb_f_cat = ttk.Combobox(panel, textvariable=self.var_f_cat, values=["Все"] + CATEGORIES, state="readonly", width=16)
        self.cb_f_cat.grid(row=1, column=1, sticky=tk.W, padx=4, pady=3)

        ttk.Label(panel, text="Единица:").grid(row=1, column=2, sticky=tk.W, padx=4, pady=3)
        self.cb_f_unit = ttk.Combobox(panel, textvariable=self.var_f_unit, values=["Все"] + UNITS, state="readonly", width=10)
        self.cb_f_unit.grid(row=1, column=3, sticky=tk.W, padx=4, pady=3)

        ttk.Label(panel, text="Наличие:").grid(row=1, column=4, sticky=tk.W, padx=4, pady=3)
        self.cb_f_avail = ttk.Combobox(
            panel,
            textvariable=self.var_f_avail,
            values=["Все", "В наличии (> 0)", "Отсутствует (0)", "Дефицит (≤ мин.)"],
            state="readonly",
            width=18,
        )
        self.cb_f_avail.grid(row=1, column=5, sticky=tk.W, padx=4, pady=3)

        ttk.Label(panel, text="Производитель:").grid(row=2, column=0, sticky=tk.W, padx=4, pady=3)
        self.cb_f_manuf = ttk.Combobox(panel, textvariable=self.var_f_manuf, state="readonly", width=16)
        self.cb_f_manuf.grid(row=2, column=1, sticky=tk.W, padx=4, pady=3)

        ttk.Label(panel, text="Место хранения:").grid(row=2, column=2, sticky=tk.W, padx=4, pady=3)
        self.cb_f_loc = ttk.Combobox(panel, textvariable=self.var_f_loc, state="readonly", width=16)
        self.cb_f_loc.grid(row=2, column=3, sticky=tk.W, padx=4, pady=3)

        ttk.Button(panel, text="Применить фильтры", command=self.apply_search_filters).grid(row=2, column=5, sticky=tk.W, padx=4, pady=3)

        for cb in (self.cb_f_cat, self.cb_f_unit, self.cb_f_avail, self.cb_f_manuf, self.cb_f_loc):
            cb.bind("<<ComboboxSelected>>", lambda _e: self.apply_search_filters())

        # Таблица результатов поиска
        tbl_frame = ttk.Frame(self.tab_search)
        tbl_frame.pack(fill=tk.BOTH, expand=True, padx=8, pady=4)

        cols = ("sku", "name", "category", "manufacturer", "unit", "price", "quantity", "min_stock", "location", "total_cost")
        self.tree_search = ttk.Treeview(tbl_frame, columns=cols, show="headings")
        headings = {
            "sku": "Артикул",
            "name": "Название",
            "category": "Категория",
            "manufacturer": "Производитель",
            "unit": "Ед.",
            "price": "Цена, ₽",
            "quantity": "Количество",
            "min_stock": "Минимум",
            "location": "Место хранения",
            "total_cost": "Стоимость, ₽",
        }
        widths = {
            "sku": 85, "name": 210, "category": 120, "manufacturer": 130,
            "unit": 55, "price": 85, "quantity": 90, "min_stock": 80,
            "location": 120, "total_cost": 125
        }
        for c in cols:
            self.tree_search.heading(c, text=headings[c])
            self.tree_search.column(c, width=widths[c], anchor=tk.E if c in ("price", "quantity", "min_stock", "total_cost") else tk.W)

        self.tree_search.tag_configure("deficit", background="#FFCDD2", foreground="#8B0000")

        vsb = ttk.Scrollbar(tbl_frame, orient=tk.VERTICAL, command=self.tree_search.yview)
        hsb = ttk.Scrollbar(tbl_frame, orient=tk.HORIZONTAL, command=self.tree_search.xview)
        self.tree_search.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)

        self.tree_search.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")
        tbl_frame.rowconfigure(0, weight=1)
        tbl_frame.columnconfigure(0, weight=1)

    def reset_search_filters(self):
        self.var_q.set("")
        self.var_f_cat.set("Все")
        self.var_f_unit.set("Все")
        self.var_f_avail.set("Все")
        self.var_f_manuf.set("Все")
        self.var_f_loc.set("Все")
        self.var_sort_by.set("По названию (А-Я)")
        self.apply_search_filters()

    def apply_search_filters(self):
        q = self.var_q.get().strip().lower()
        f_cat = self.var_f_cat.get()
        f_unit = self.var_f_unit.get()
        f_avail = self.var_f_avail.get()
        f_manuf = self.var_f_manuf.get()
        f_loc = self.var_f_loc.get()
        sort_by = self.var_sort_by.get()

        items = list(self.core.materials.values())
        filtered = []
        for m in items:
            if q:
                hay = f"{m['sku']} {m['name']} {m['manufacturer']} {m['location']}".lower()
                if q not in hay:
                    continue
            if f_cat != "Все" and m["category"] != f_cat:
                continue
            if f_unit != "Все" and m["unit"] != f_unit:
                continue
            if f_manuf != "Все" and m["manufacturer"] != f_manuf:
                continue
            if f_loc != "Все" and m["location"] != f_loc:
                continue
            if f_avail == "В наличии (> 0)" and m["quantity"] <= 0:
                continue
            elif f_avail == "Отсутствует (0)" and m["quantity"] != 0:
                continue
            elif f_avail == "Дефицит (≤ мин.)" and m["quantity"] > m["min_stock"]:
                continue
            filtered.append(m)

        if sort_by == "По названию (А-Я)":
            filtered.sort(key=lambda x: x["name"].lower())
        elif sort_by == "По цене (возр.)":
            filtered.sort(key=lambda x: x["price"])
        elif sort_by == "По цене (убыв.)":
            filtered.sort(key=lambda x: x["price"], reverse=True)
        elif sort_by == "По количеству (возр.)":
            filtered.sort(key=lambda x: x["quantity"])
        elif sort_by == "По количеству (убыв.)":
            filtered.sort(key=lambda x: x["quantity"], reverse=True)
        elif sort_by == "По стоимости (убыв.)":
            filtered.sort(key=lambda x: x["quantity"] * x["price"], reverse=True)
        elif sort_by == "По минимуму (убыв.)":
            filtered.sort(key=lambda x: x["min_stock"], reverse=True)

        for row_id in self.tree_search.get_children():
            self.tree_search.delete(row_id)
        for m in filtered:
            cost = round(m["price"] * m["quantity"], 2)
            tags = ("deficit",) if m["quantity"] <= m["min_stock"] else ()
            self.tree_search.insert("", tk.END, values=(
                m["sku"], m["name"], m["category"], m["manufacturer"],
                m["unit"], f"{m['price']:.2f}", m["quantity"], m["min_stock"],
                m["location"], f"{cost:.2f}"
            ), tags=tags)

    # =========================================================================
    # ВКЛАДКА 6: ОТЧЁТНОСТЬ И ИСТОРИЯ ОПЕРАЦИЙ
    # =========================================================================
    def _init_tab_reports(self):
        sub_nb = ttk.Notebook(self.tab_reports)
        sub_nb.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)

        f_mov = ttk.Frame(sub_nb)
        f_sup = ttk.Frame(sub_nb)
        f_ops = ttk.Frame(sub_nb)

        sub_nb.add(f_mov, text="Отчёт движения материала за период")
        sub_nb.add(f_sup, text="Отчёт по поставщикам")
        sub_nb.add(f_ops, text="Полная история операций")

        # 1. Отчёт движения
        top_m = ttk.Frame(f_mov, padding=8)
        top_m.pack(fill=tk.X)

        self.var_rep_mat = tk.StringVar()
        self.var_rep_from = tk.StringVar(value=datetime.now().strftime("%Y-%m-01"))
        self.var_rep_to = tk.StringVar(value=datetime.now().strftime("%Y-%m-%d"))

        ttk.Label(top_m, text="Материал:").pack(side=tk.LEFT, padx=4)
        self.cb_rep_mat = ttk.Combobox(top_m, textvariable=self.var_rep_mat, state="readonly", width=36)
        self.cb_rep_mat.pack(side=tk.LEFT, padx=4)

        ttk.Label(top_m, text="С:").pack(side=tk.LEFT, padx=4)
        ttk.Entry(top_m, textvariable=self.var_rep_from, width=12).pack(side=tk.LEFT, padx=4)

        ttk.Label(top_m, text="По:").pack(side=tk.LEFT, padx=4)
        ttk.Entry(top_m, textvariable=self.var_rep_to, width=12).pack(side=tk.LEFT, padx=4)

        ttk.Button(top_m, text="Сформировать отчёт", command=self.on_build_movement_report).pack(side=tk.LEFT, padx=8)

        self.txt_mov_report = tk.Text(f_mov, height=22, font=("Consolas", 10), padx=10, pady=10)
        self.txt_mov_report.pack(fill=tk.BOTH, expand=True, padx=8, pady=6)

        # 2. Отчёт поставщиков
        cols_s = ("supplier", "deliveries_count", "total_cost", "materials_list")
        self.tree_suppliers = ttk.Treeview(f_sup, columns=cols_s, show="headings")
        self.tree_suppliers.heading("supplier", text="Поставщик")
        self.tree_suppliers.heading("deliveries_count", text="Число поставок")
        self.tree_suppliers.heading("total_cost", text="Общая стоимость поставок, ₽")
        self.tree_suppliers.heading("materials_list", text="Поставленные материалы")
        self.tree_suppliers.column("supplier", width=220)
        self.tree_suppliers.column("deliveries_count", width=130, anchor=tk.E)
        self.tree_suppliers.column("total_cost", width=190, anchor=tk.E)
        self.tree_suppliers.column("materials_list", width=520)
        self.tree_suppliers.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)

        # 3. История операций
        cols_o = ("date", "op_type", "material", "quantity", "new_balance", "responsible", "basis")
        self.tree_ops = ttk.Treeview(f_ops, columns=cols_o, show="headings")
        headings_o = {
            "date": "Дата",
            "op_type": "Вид операции",
            "material": "Материал",
            "quantity": "Изменение",
            "new_balance": "Новый остаток",
            "responsible": "Ответственное лицо",
            "basis": "Основание",
        }
        widths_o = {
            "date": 95, "op_type": 200, "material": 210, "quantity": 95,
            "new_balance": 110, "responsible": 150, "basis": 260
        }
        for c in cols_o:
            self.tree_ops.heading(c, text=headings_o[c])
            self.tree_ops.column(c, width=widths_o[c], anchor=tk.E if c in ("quantity", "new_balance") else tk.W)

        vsb_o = ttk.Scrollbar(f_ops, orient=tk.VERTICAL, command=self.tree_ops.yview)
        self.tree_ops.configure(yscrollcommand=vsb_o.set)
        self.tree_ops.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(8, 0), pady=8)
        vsb_o.pack(side=tk.RIGHT, fill=tk.Y, padx=(0, 8), pady=8)

    def on_build_movement_report(self):
        sku = self._extract_sku(self.var_rep_mat.get())
        if not sku:
            messagebox.showwarning("Внимание", "Выберите материал для отчёта.")
            return
        try:
            rep = self.core.movement_report(sku, self.var_rep_from.get(), self.var_rep_to.get())
            lines = [
                f"ОТЧЁТ О ДВИЖЕНИИ МАТЕРИАЛА ЗА ПЕРИОД с {rep['date_from']} по {rep['date_to']}",
                "=" * 76,
                f"Артикул:           {rep['sku']}",
                f"Наименование:      {rep['material_name']} ({rep['unit']})",
                "-" * 76,
                f"Начальный остаток: {rep['start_balance']} {rep['unit']}",
                f"Поступление (+):   {rep['incoming']} {rep['unit']}",
                f"Выдача (-):        {rep['issued']} {rep['unit']}",
                f"Списание (-):      {rep['written_off']} {rep['unit']}",
                f"Корректировки:     {rep['adjustments']:+g} {rep['unit']}",
                "-" * 76,
                f"КОНЕЧНЫЙ ОСТАТОК:  {rep['end_balance']} {rep['unit']}",
                "=" * 76,
                "Операции за выбранный период:",
            ]
            if not rep["operations"]:
                lines.append("  За указанный период операций не зафиксировано.")
            else:
                for op in rep["operations"]:
                    lines.append(
                        f"  [{op['date']}] {op['op_type']}: {op['quantity']:+g} {rep['unit']} "
                        f"-> ост. {op['new_balance']} | Отв.: {op['responsible']} | {op['basis']}"
                    )
            self.txt_mov_report.delete("1.0", tk.END)
            self.txt_mov_report.insert("1.0", "\n".join(lines))
        except Exception as e:
            messagebox.showerror("Ошибка отчёта", str(e))

    # =========================================================================
    # ОБНОВЛЕНИЕ ИНТЕРФЕЙСА И ОБЩИЕ ДЕЙСТВИЯ
    # =========================================================================
    @staticmethod
    def _extract_sku(combo_text):
        if not combo_text or " | " not in combo_text:
            return ""
        return combo_text.split(" | ", 1)[0].strip()

    def refresh_all_views(self):
        # 1. Каталог материалов
        for row_id in self.tree_materials.get_children():
            self.tree_materials.delete(row_id)
        for m in self.core.materials.values():
            cost = round(m["price"] * m["quantity"], 2)
            tags = ("deficit",) if m["quantity"] <= m["min_stock"] else ()
            self.tree_materials.insert("", tk.END, values=(
                m["sku"], m["name"], m["category"], m["manufacturer"],
                m["unit"], f"{m['price']:.2f}", m["quantity"], m["min_stock"],
                m["location"], f"{cost:.2f}"
            ), tags=tags)

        # Списки выбора материалов в Combobox
        mat_choices = [f"{m['sku']} | {m['name']} ({m['unit']})" for m in self.core.materials.values()]
        for cb in (self.cb_rec_mat, self.cb_iss_mat, self.cb_inv_mat, self.cb_rep_mat):
            cb["values"] = mat_choices

        # Фильтры производителей и мест хранения
        manufs = sorted({m["manufacturer"] for m in self.core.materials.values()})
        locs = sorted({m["location"] for m in self.core.materials.values()})
        self.cb_f_manuf["values"] = ["Все"] + manufs
        self.cb_f_loc["values"] = ["Все"] + locs

        # 2. Журнал поступлений
        for row_id in self.tree_receipts.get_children():
            self.tree_receipts.delete(row_id)
        for r in self.core.receipts:
            self.tree_receipts.insert("", tk.END, values=(
                r["doc_no"], r["date"], r["supplier"],
                f"{r['sku']} — {r['material_name']}",
                r["quantity"], f"{r['price']:.2f}", f"{r['total']:.2f}", r["responsible"]
            ))

        # 3. Журнал выдачи
        for row_id in self.tree_issues.get_children():
            self.tree_issues.delete(row_id)
        for r in self.core.issues:
            self.tree_issues.insert("", tk.END, values=(
                r["doc_no"], r["date"], r["op_type"], r["recipient"], r["project_obj"],
                f"{r['sku']} — {r['material_name']}", r["quantity"], r["purpose"], r["responsible"]
            ))

        # 4. Вкладка Остатки и статистика
        stats = self.core.get_statistics()
        self.lbl_stat_items.config(text=f"Наименований: {stats['total_items']}")
        self.lbl_stat_qty.config(text=f"Суммарное количество: {stats['total_qty']}")
        self.lbl_stat_cost.config(text=f"Общая стоимость: {stats['total_cost']:,.2f} ₽")
        self.lbl_stat_zero.config(text=f"Отсутствующие (0): {stats['zero_items']}")
        self.lbl_stat_def.config(text=f"Дефицит (≤ мин.): {stats['deficit_items']}")

        for row_id in self.tree_stock.get_children():
            self.tree_stock.delete(row_id)
        for m in self.core.materials.values():
            is_def = m["quantity"] <= m["min_stock"]
            planned = max(m.get("planned_stock", m["min_stock"] * 2), m["min_stock"])
            to_ord = max(0.0, round(planned - m["quantity"], 4)) if is_def else 0.0
            status = "ДЕФИЦИТ!" if is_def else "Норма"
            self.tree_stock.insert("", tk.END, values=(
                m["sku"], m["name"], m["unit"], m["quantity"],
                m["min_stock"], planned, to_ord, status, m["location"]
            ), tags=("deficit" if is_def else "ok",))

        # 5. Поиск
        self.apply_search_filters()

        # 6. Поставщики и операции
        for row_id in self.tree_suppliers.get_children():
            self.tree_suppliers.delete(row_id)
        for s in self.core.suppliers.values():
            self.tree_suppliers.insert("", tk.END, values=(
                s["supplier"], s["deliveries_count"], f"{s['total_cost']:,.2f}", s["materials_list"]
            ))

        for row_id in self.tree_ops.get_children():
            self.tree_ops.delete(row_id)
        for op in reversed(self.core.operations):
            self.tree_ops.insert("", tk.END, values=(
                op["date"], op["op_type"], f"{op['sku']} — {op['material_name']}",
                f"{op['quantity']:+g}", op["new_balance"], op["responsible"], op["basis"]
            ))

    def _check_deficit_alert(self, initial=False):
        deficits = self.core.get_deficit_materials()
        if deficits:
            self.lbl_deficit_banner.config(text=f"ВНИМАНИЕ: дефицит по {len(deficits)} поз.!")
            if not initial:
                names = ", ".join(f"{d['name']} ({d['quantity']}/{d['min_stock']})" for d in deficits[:5])
                messagebox.showwarning(
                    "Контроль минимального остатка",
                    f"Обнаружен дефицит материалов ({len(deficits)} поз.):\n{names}\n\nПозиции добавлены в список закупки.",
                )
        else:
            self.lbl_deficit_banner.config(text="")

    def open_procurement_window(self):
        ProcurementWindow(self, self.core)

    def manual_save(self):
        try:
            self.core.save_all()
            messagebox.showinfo("Сохранение", f"Все данные успешно сохранены в папку «{self.core.data_dir}».")
        except Exception as e:
            messagebox.showerror("Ошибка сохранения", str(e))

    def make_backup(self):
        try:
            path = self.core.create_backup()
            messagebox.showinfo("Резервная копия", f"Резервная копия создана:\n{path}")
        except Exception as e:
            messagebox.showerror("Ошибка резервного копирования", str(e))


# =============================================================================
# АВТОТЕСТЫ (Задание 47)
# =============================================================================
class TestWarehouseSystem(unittest.TestCase):
    def setUp(self):
        self.test_dir = "_test_wh_data"
        self.test_bak = "_test_wh_bak"
        if os.path.exists(self.test_dir):
            shutil.rmtree(self.test_dir)
        if os.path.exists(self.test_bak):
            shutil.rmtree(self.test_bak)
        self.core = WarehouseCore(data_dir=self.test_dir, backup_dir=self.test_bak)
        self.core.load_all()

    def tearDown(self):
        if os.path.exists(self.test_dir):
            shutil.rmtree(self.test_dir)
        if os.path.exists(self.test_bak):
            shutil.rmtree(self.test_bak)

    def test_validation_and_duplicates(self):
        with self.assertRaises(ValueError):
            self.core.add_material("", "Цемент", "Смеси", "Holcim", "меш", 450, 10, 5, "Склад А")
        with self.assertRaises(ValueError):
            self.core.add_material("CEM-01", "Цемент", "Смеси", "Holcim", "меш", -100, 10, 5, "Склад А")

        self.core.add_material("CEM-01", "Цемент М500", "Смеси", "Holcim", "меш", 450, 10, 5, "Склад А")
        with self.assertRaises(ValueError):
            self.core.add_material("CEM-01", "Дубликат", "Смеси", "Holcim", "меш", 450, 10, 5, "Склад А")

    def test_receipt_issue_and_negative_protection(self):
        self.core.add_material("BRK-01", "Кирпич красный", "Кирпич", "ЛСР", "шт", 25, 100, 50, "Зона Б", planned_stock=300)
        self.core.register_receipt("IN-0001", "2026-12-10", "ООО СтройСнаб", "BRK-01", 50, 26, "Иванов И.И.", True)
        self.assertEqual(self.core.materials["BRK-01"]["quantity"], 150)
        self.assertEqual(self.core.materials["BRK-01"]["price"], 26)

        with self.assertRaises(ValueError):
            self.core.register_issue("OUT-0001", "2026-12-11", "Выдача", "Петров", "ЖК Север", "BRK-01", 200, "Кладка", "Сидоров")

        self.core.register_issue("OUT-0001", "2026-12-11", "Выдача", "Петров", "ЖК Север", "BRK-01", 120, "Кладка", "Сидоров")
        self.assertEqual(self.core.materials["BRK-01"]["quantity"], 30)

        deficits = self.core.get_deficit_materials()
        self.assertEqual(len(deficits), 1)
        self.assertEqual(deficits[0]["to_order"], 270)

    def test_inventory_and_persistence(self):
        self.core.add_material("STL-01", "Арматура 12мм", "Металлопрокат", "Северсталь", "т", 65000, 10, 2, "Площадка 1")
        book, fact, diff = self.core.run_inventory_adjustment("STL-01", "8.5", "Кладовщик")
        self.assertEqual(diff, -1.5)
        self.assertEqual(self.core.materials["STL-01"]["quantity"], 8.5)

        # Проверка перезагрузки из CSV
        core2 = WarehouseCore(data_dir=self.test_dir, backup_dir=self.test_bak)
        core2.load_all()
        self.assertIn("STL-01", core2.materials)
        self.assertEqual(core2.materials["STL-01"]["quantity"], 8.5)


if __name__ == "__main__":
    import sys
    if "--test" in sys.argv:
        sys.argv.remove("--test")
        unittest.main()
    else:
        app = WarehouseApp()
        app.mainloop()
