import os
import sys
import re
import random
import sqlite3
import platform
import subprocess
from datetime import datetime
import tkinter as tk
from tkinter import ttk, messagebox, simpledialog

# Librería para generar PDFs
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

# ==============================================================================
# CONFIGURACIÓN DE RUTAS PERSISTENTES (No se pierden al reiniciar la laptop)
# ==============================================================================
CARPETA_DATOS = os.path.join(os.path.expanduser("~"), "SistemaFacturacion")
if not os.path.exists(CARPETA_DATOS):
    os.makedirs(CARPETA_DATOS)

DB_NAME = os.path.join(CARPETA_DATOS, "facturacion.db")
CARPETA_TICKETS = os.path.join(CARPETA_DATOS, "tickets_pdf")

# Crear carpeta para los PDF si no existe
if not os.path.exists(CARPETA_TICKETS):
    os.makedirs(CARPETA_TICKETS)


# ==============================================================================
# UTILIDAD: CENTRAR VENTANAS EN PANTALLA
# ==============================================================================
def centrar_ventana(ventana, ancho, alto):
    """Centra cualquier ventana en la pantalla."""
    ventana.update_idletasks()
    pantalla_w = ventana.winfo_screenwidth()
    pantalla_h = ventana.winfo_screenheight()
    x = (pantalla_w // 2) - (ancho // 2)
    y = (pantalla_h // 2) - (alto // 2)
    ventana.geometry(f"{ancho}x{alto}+{x}+{y}")


# ==============================================================================
# 1. BASE DE DATOS (SQLite Persistente)
# ==============================================================================
def inicializar_db():
    """Crea las tablas necesarias y migra columnas nuevas si la BD ya existía."""
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()

    # Tabla de usuarios (Admin y Empleado)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS usuarios (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            usuario TEXT UNIQUE NOT NULL,
            clave TEXT NOT NULL,
            rol TEXT NOT NULL,
            nombre_completo TEXT DEFAULT '',
            identificacion TEXT DEFAULT '',
            direccion TEXT DEFAULT '',
            telefono TEXT DEFAULT '',
            numero_empleado TEXT DEFAULT ''
        )
    """)

    # Migración segura si la tabla usuarios ya existía sin las nuevas columnas
    cursor.execute("PRAGMA table_info(usuarios)")
    cols_usuarios = [c[1] for c in cursor.fetchall()]
    for col, tipo in [
        ("nombre_completo", "TEXT DEFAULT ''"),
        ("identificacion", "TEXT DEFAULT ''"),
        ("direccion", "TEXT DEFAULT ''"),
        ("telefono", "TEXT DEFAULT ''"),
        ("numero_empleado", "TEXT DEFAULT ''"),
    ]:
        if col not in cols_usuarios:
            cursor.execute(f"ALTER TABLE usuarios ADD COLUMN {col} {tipo}")

    # Tabla de inventario
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS productos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            codigo TEXT UNIQUE NOT NULL,
            nombre TEXT NOT NULL,
            precio REAL NOT NULL,
            stock INTEGER NOT NULL
        )
    """)

    # Tabla de clientes
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS clientes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nombre TEXT NOT NULL,
            apellidos TEXT NOT NULL,
            dui TEXT UNIQUE NOT NULL,
            telefono TEXT NOT NULL,
            direccion TEXT NOT NULL
        )
    """)

    # Tabla de tickets (historial de ventas)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS tickets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            fecha TEXT NOT NULL,
            cliente TEXT NOT NULL,
            vendedor TEXT NOT NULL,
            total REAL NOT NULL,
            detalle TEXT NOT NULL,
            ruta_pdf TEXT NOT NULL
        )
    """)

    # Insertar usuarios por defecto si la tabla está vacía
    cursor.execute("SELECT COUNT(*) FROM usuarios")
    if cursor.fetchone()[0] == 0:
        cursor.execute(
            """INSERT INTO usuarios (usuario, clave, rol, nombre_completo, identificacion, direccion, telefono, numero_empleado)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            ("admin", "admin123", "admin", "Admin Principal", "00000000-1", "Oficina Central", "0000-0000", "AP0001")
        )
        cursor.execute(
            """INSERT INTO usuarios (usuario, clave, rol, nombre_completo, identificacion, direccion, telefono, numero_empleado)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            ("empleado", "emp123", "empleado", "Empleado Demo", "00000000-2", "Sucursal 1", "0000-0000", "ED0002")
        )

    # Insertar productos de ejemplo si el inventario está vacío
    cursor.execute("SELECT COUNT(*) FROM productos")
    if cursor.fetchone()[0] == 0:
        ejemplos = [
            ("P001", "Teclado Mecánico", 45.00, 15),
            ("P002", "Mouse Inalámbrico", 20.50, 30),
            ("P003", "Monitor 24 pulgadas", 150.00, 8),
        ]
        cursor.executemany(
            "INSERT INTO productos (codigo, nombre, precio, stock) VALUES (?, ?, ?, ?)",
            ejemplos
        )

    # Insertar un cliente general de ejemplo si no hay clientes
    cursor.execute("SELECT COUNT(*) FROM clientes")
    if cursor.fetchone()[0] == 0:
        cursor.execute(
            "INSERT INTO clientes (nombre, apellidos, dui, telefono, direccion) VALUES (?, ?, ?, ?, ?)",
            ("Cliente", "General", "00000000-0", "0000-0000", "Ciudad")
        )

    conn.commit()
    conn.close()


# ==============================================================================
# 2. FUNCIONES DE PDF E IMPRESIÓN (Compatible con Kali Linux y Windows)
# ==============================================================================
def generar_pdf_ticket(ticket_id, fecha, datos_cliente, vendedor, metodo_pago, items, total):
    """Genera un archivo PDF con el diseño del ticket de compra y todos los datos del cliente."""
    nombre_archivo = f"ticket_{ticket_id}.pdf"
    ruta_completa = os.path.join(CARPETA_TICKETS, nombre_archivo)

    # Tamaño tipo ticket térmico (80mm de ancho aprox)
    ancho, alto = 260, 480 + (len(items) * 20)
    c = canvas.Canvas(ruta_completa, pagesize=(ancho, alto))

    y = alto - 30
    c.setFont("Helvetica-Bold", 12)
    c.drawCentredString(ancho / 2, y, "MI NEGOCIO S.A.")
    y -= 15
    c.setFont("Helvetica", 8)
    c.drawCentredString(ancho / 2, y, "Comprobante de Venta")
    y -= 15
    c.drawString(15, y, "-" * 54)
    y -= 15

    # Datos del ticket
    c.drawString(15, y, f"Ticket N°: {ticket_id}")
    y -= 12
    c.drawString(15, y, f"Fecha: {fecha}")
    y -= 12
    c.drawString(15, y, f"Vendedor: {vendedor}")
    y -= 12
    c.drawString(15, y, f"Método de Pago: {metodo_pago}")
    y -= 15
    c.drawString(15, y, "-" * 54)
    y -= 12

    # Datos completos del cliente
    c.setFont("Helvetica-Bold", 8)
    c.drawString(15, y, "DATOS DEL CLIENTE:")
    y -= 12
    c.setFont("Helvetica", 8)
    c.drawString(15, y, f"Nombre: {datos_cliente['nombre']} {datos_cliente['apellidos']}")
    y -= 11
    c.drawString(15, y, f"DUI: {datos_cliente['dui']}")
    y -= 11
    c.drawString(15, y, f"Teléfono: {datos_cliente['telefono']}")
    y -= 11
    c.drawString(15, y, f"Dirección: {datos_cliente['direccion'][:34]}")
    y -= 14
    c.drawString(15, y, "-" * 54)
    y -= 15

    # Encabezado de productos
    c.setFont("Helvetica-Bold", 8)
    c.drawString(15, y, "Cant  Producto")
    c.drawRightString(ancho - 15, y, "Subtotal")
    y -= 12
    c.setFont("Helvetica", 8)

    # Lista de productos
    for item in items:
        texto = f"{item['cantidad']}x  {item['nombre'][:18]}"
        c.drawString(15, y, texto)
        c.drawRightString(ancho - 15, y, f"${item['subtotal']:.2f}")
        y -= 14

    y -= 5
    c.drawString(15, y, "-" * 54)
    y -= 18

    # Total
    c.setFont("Helvetica-Bold", 11)
    c.drawString(15, y, "TOTAL:")
    c.drawRightString(ancho - 15, y, f"${total:.2f}")
    y -= 30

    c.setFont("Helvetica-Oblique", 8)
    c.drawCentredString(ancho / 2, y, "¡Gracias por su compra!")

    c.save()
    return ruta_completa


def abrir_o_imprimir_pdf(ruta_pdf):
    """Abre el PDF en el visor del sistema (Windows o Linux) para verlo o imprimirlo."""
    if not os.path.exists(ruta_pdf):
        messagebox.showerror("Error", f"No se encontró el archivo PDF:\n{ruta_pdf}")
        return

    sistema = platform.system()
    try:
        if sistema == "Windows":
            os.startfile(ruta_pdf)
        elif sistema == "Darwin":  # macOS
            subprocess.call(["open", ruta_pdf])
        else:  # Linux (Kali Linux, Ubuntu, etc.)
            subprocess.call(["xdg-open", ruta_pdf])
    except Exception as e:
        messagebox.showerror("Error al abrir PDF", f"No se pudo abrir el PDF automáticamente:\n{e}")


# ==============================================================================
# 3. VENTANA DE INICIO DE SESIÓN (LOGIN)
# ==============================================================================
class LoginWindow:
    def __init__(self, root):
        self.root = root
        self.root.title("Inicio de Sesión - Sistema de Facturación")
        centrar_ventana(self.root, 360, 260)
        self.root.resizable(False, False)

        frame = ttk.Frame(root, padding=20)
        frame.pack(expand=True, fill="both")

        ttk.Label(frame, text="SISTEMA DE FACTURACIÓN", font=("Arial", 13, "bold")).pack(pady=(0, 15))

        ttk.Label(frame, text="Usuario:").pack(anchor="w")
        self.entry_user = ttk.Entry(frame, width=30)
        self.entry_user.pack(pady=5)

        ttk.Label(frame, text="Contraseña:").pack(anchor="w")
        self.entry_pass = ttk.Entry(frame, width=30, show="*")
        self.entry_pass.pack(pady=5)

        ttk.Button(frame, text="Iniciar Sesión", command=self.verificar_login).pack(pady=15, fill="x")

        info = "Usar solo con autorizacion del administrador del sistema"
        ttk.Label(frame, text=info, font=("Arial", 8), foreground="gray", justify="center").pack()

        # Permitir presionar Enter para iniciar sesión
        self.root.bind("<Return>", lambda event: self.verificar_login())

    def verificar_login(self):
        usuario = self.entry_user.get().strip()
        clave = self.entry_pass.get().strip()

        conn = sqlite3.connect(DB_NAME)
        cursor = conn.cursor()
        cursor.execute(
            "SELECT rol FROM usuarios WHERE usuario = ? AND clave = ?",
            (usuario, clave)
        )
        resultado = cursor.fetchone()
        conn.close()

        if resultado:
            rol = resultado[0]
            self.root.destroy()  # Cerrar login
            abrir_sistema_principal(usuario, rol)
        else:
            messagebox.showerror("Acceso denegado", "Usuario o contraseña incorrectos.")


# ==============================================================================
# 4. SISTEMA PRINCIPAL
# ==============================================================================
class SistemaFacturacion:
    def __init__(self, root, usuario, rol):
        self.root = root
        self.usuario = usuario
        self.rol = rol  # 'admin' o 'empleado'
        self.carrito = []  # Lista de productos en la venta actual
        self.lista_clientes_db = []
        self.cliente_seleccionado = None
        self._ultimo_tamano = (980, 680)
        self._recentrando = False

        self.root.title(f"Sistema de Facturación | Usuario: {usuario} ({rol.upper()})")
        centrar_ventana(self.root, 980, 680)

        # Recentrar automáticamente si el usuario reduce o cambia el tamaño de la ventana
        self.root.bind("<Configure>", self._mantener_centrado)

        # Barra superior
        top_bar = ttk.Frame(root, padding=10)
        top_bar.pack(fill="x")
        ttk.Label(
            top_bar,
            text=f"Bienvenido, {usuario}  |  Rol: {rol.upper()}",
            font=("Arial", 11, "bold")
        ).pack(side="left")
        ttk.Button(top_bar, text="Cerrar Sesión", command=self.cerrar_sesion).pack(side="right")

        # Pestañas principales
        self.notebook = ttk.Notebook(root)
        self.notebook.pack(expand=True, fill="both", padx=10, pady=5)

        self.tab_ventas = ttk.Frame(self.notebook)
        self.tab_clientes = ttk.Frame(self.notebook)
        self.tab_tickets = ttk.Frame(self.notebook)

        self.notebook.add(self.tab_ventas, text="🛒 Nueva Venta / Facturación")
        self.notebook.add(self.tab_clientes, text="👤 Clientes")

        # Solo el ADMIN tiene las pestañas de gestión de inventario y empleados
        if self.rol == "admin":
            self.tab_inventario = ttk.Frame(self.notebook)
            self.notebook.add(self.tab_inventario, text="📦 Inventario (Admin)")
            self.construir_tab_inventario()

            self.tab_empleados = ttk.Frame(self.notebook)
            self.notebook.add(self.tab_empleados, text="👥 Empleados (Admin)")
            self.construir_tab_empleados()

        self.notebook.add(self.tab_tickets, text="🧾 Historial de Tickets")

        # Construir vistas
        self.construir_tab_ventas()
        self.construir_tab_clientes()
        self.construir_tab_tickets()

        # Cargar datos iniciales
        self.cargar_productos_en_combobox()
        self.cargar_tabla_clientes()
        self.cargar_clientes_en_combobox()
        if self.rol == "admin":
            self.cargar_tabla_inventario()
            self.cargar_tabla_empleados()
        self.cargar_tabla_tickets()

    def _mantener_centrado(self, event):
        """Centra la ventana automáticamente cuando cambia su tamaño (por ejemplo, al reducirla)."""
        if event.widget is self.root and not self._recentrando:
            nuevo_tamano = (event.width, event.height)
            if nuevo_tamano != self._ultimo_tamano:
                self._ultimo_tamano = nuevo_tamano
                self._recentrando = True
                self.root.after(10, self._aplicar_centro)

    def _aplicar_centro(self):
        w, h = self._ultimo_tamano
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        x = max(0, (sw // 2) - (w // 2))
        y = max(0, (sh // 2) - (h // 2))
        self.root.geometry(f"{w}x{h}+{x}+{y}")
        self._recentrando = False

    def _validar_dui_10(self, ident):
        """Valida que el DUI/Identificación tenga exactamente 10 caracteres (9 números y 1 guion medio, ej. 12345678-9)."""
        return len(ident) == 10 and ident.count("-") == 1 and ident.replace("-", "").isdigit()

    def _centrar_columnas(self, tree, columnas):
        """Centra el encabezado y todos los datos en las columnas de una tabla Treeview."""
        for col in columnas:
            tree.heading(col, anchor="center")
            tree.column(col, anchor="center")

    def cerrar_sesion(self):
        self.root.destroy()
        iniciar_app()

    # --------------------------------------------------------------------------
    # PESTAÑA 1: VENTAS / FACTURACIÓN (Disponible para Admin y Empleado)
    # --------------------------------------------------------------------------
    def construir_tab_ventas(self):
        frame_sup = ttk.LabelFrame(self.tab_ventas, text="Datos de la Venta", padding=10)
        frame_sup.pack(fill="x", padx=10, pady=5)

        # Selección de Cliente desde la BD
        ttk.Label(frame_sup, text="Cliente:").grid(row=0, column=0, padx=5, pady=5, sticky="w")
        self.combo_clientes = ttk.Combobox(frame_sup, width=45, state="readonly")
        self.combo_clientes.grid(row=0, column=1, padx=5, pady=5, sticky="w")
        self.combo_clientes.bind("<<ComboboxSelected>>", self.mostrar_datos_cliente_venta)

        # Recuadro con todos los datos del cliente seleccionado
        self.lbl_datos_cliente = ttk.Label(
            frame_sup,
            text="Seleccione un cliente para ver sus datos.",
            foreground="#333333",
            justify="left"
        )
        self.lbl_datos_cliente.grid(row=1, column=0, columnspan=5, padx=5, pady=(2, 8), sticky="w")

        # Selección de producto del inventario
        ttk.Label(frame_sup, text="Producto (del Inventario):").grid(row=2, column=0, padx=5, pady=5, sticky="w")
        self.combo_productos = ttk.Combobox(frame_sup, width=45, state="readonly")
        self.combo_productos.grid(row=2, column=1, padx=5, pady=5)

        ttk.Label(frame_sup, text="Cantidad:").grid(row=2, column=2, padx=5, pady=5)
        self.entry_cantidad = ttk.Entry(frame_sup, width=8)
        self.entry_cantidad.insert(0, "1")
        self.entry_cantidad.grid(row=2, column=3, padx=5, pady=5)

        ttk.Button(frame_sup, text="Agregar al Carrito", command=self.agregar_al_carrito).grid(row=2, column=4, padx=10)

        # Tabla del carrito
        columnas = ("codigo", "nombre", "precio", "cantidad", "subtotal")
        self.tree_carrito = ttk.Treeview(self.tab_ventas, columns=columnas, show="headings", height=11)
        self.tree_carrito.heading("codigo", text="Código")
        self.tree_carrito.heading("nombre", text="Producto")
        self.tree_carrito.heading("precio", text="Precio Unit. ($)")
        self.tree_carrito.heading("cantidad", text="Cant.")
        self.tree_carrito.heading("subtotal", text="Subtotal ($)")
        self._centrar_columnas(self.tree_carrito, columnas)
        self.tree_carrito.pack(fill="both", expand=True, padx=10, pady=5)

        # Barra de edición de productos en el carrito
        frame_edit = ttk.Frame(self.tab_ventas, padding=(10, 2))
        frame_edit.pack(fill="x")
        ttk.Button(frame_edit, text="✏️ Modificar Cantidad Seleccionada", command=self.modificar_item_carrito).pack(side="left", padx=5)
        ttk.Button(frame_edit, text="🗑️ Quitar del Carrito", command=self.eliminar_item_carrito).pack(side="left", padx=5)

        # Método de pago (Efectivo / Tarjeta)
        self.var_metodo_pago = tk.StringVar(value="Efectivo")
        ttk.Label(frame_edit, text="Método de Pago:").pack(side="right", padx=(10, 5))
        ttk.Radiobutton(frame_edit, text="Tarjeta", variable=self.var_metodo_pago, value="Tarjeta").pack(side="right", padx=5)
        ttk.Radiobutton(frame_edit, text="Efectivo", variable=self.var_metodo_pago, value="Efectivo").pack(side="right", padx=5)

        # Barra inferior de totales y botones
        frame_inf = ttk.Frame(self.tab_ventas, padding=10)
        frame_inf.pack(fill="x")

        self.lbl_total = ttk.Label(frame_inf, text="TOTAL: $0.00", font=("Arial", 16, "bold"))
        self.lbl_total.pack(side="left")

        ttk.Button(frame_inf, text="🧹 Limpiar Carrito", command=self.limpiar_carrito).pack(side="right", padx=5)
        ttk.Button(
            frame_inf,
            text="💾 Cobrar y Generar Ticket PDF",
            command=self.finalizar_venta
        ).pack(side="right", padx=5)

    def cargar_clientes_en_combobox(self):
        """Carga los clientes registrados en el combobox de ventas."""
        conn = sqlite3.connect(DB_NAME)
        cursor = conn.cursor()
        cursor.execute("SELECT id, nombre, apellidos, dui, telefono, direccion FROM clientes ORDER BY id ASC")
        self.lista_clientes_db = cursor.fetchall()
        conn.close()

        opciones = [f"{c[1]} {c[2]} | DUI: {c[3]}" for c in self.lista_clientes_db]
        self.combo_clientes["values"] = opciones
        if opciones:
            self.combo_clientes.current(0)
            self.mostrar_datos_cliente_venta()
        else:
            self.cliente_seleccionado = None
            self.lbl_datos_cliente.config(text="No hay clientes registrados. Agregue uno en la pestaña Clientes.")

    def mostrar_datos_cliente_venta(self, event=None):
        """Muestra todos los datos del cliente seleccionado en la sección de ventas."""
        idx = self.combo_clientes.current()
        if idx < 0 or idx >= len(self.lista_clientes_db):
            return
        c = self.lista_clientes_db[idx]
        self.cliente_seleccionado = {
            "id": c[0],
            "nombre": c[1],
            "apellidos": c[2],
            "dui": c[3],
            "telefono": c[4],
            "direccion": c[5]
        }
        texto = (
            f"Cliente: {c[1]} {c[2]}   |   DUI: {c[3]}   |   "
            f"Teléfono: {c[4]}   |   Dirección: {c[5]}"
        )
        self.lbl_datos_cliente.config(text=texto)

    def cargar_productos_en_combobox(self):
        """Obtiene los productos del inventario para seleccionarlos en la venta."""
        conn = sqlite3.connect(DB_NAME)
        cursor = conn.cursor()
        cursor.execute("SELECT codigo, nombre, precio, stock FROM productos WHERE stock > 0")
        self.lista_productos_db = cursor.fetchall()
        conn.close()

        opciones = [f"{p[0]} - {p[1]} | ${p[2]:.2f} (Stock: {p[3]})" for p in self.lista_productos_db]
        self.combo_productos["values"] = opciones
        if opciones:
            self.combo_productos.current(0)

    def agregar_al_carrito(self):
        idx = self.combo_productos.current()
        if idx < 0:
            messagebox.showwarning("Aviso", "No hay productos disponibles en inventario.")
            return

        try:
            cantidad = int(self.entry_cantidad.get())
            if cantidad <= 0:
                raise ValueError
        except ValueError:
            messagebox.showerror("Error", "Ingrese una cantidad válida mayor a 0.")
            return

        codigo, nombre, precio, stock = self.lista_productos_db[idx]
        if cantidad > stock:
            messagebox.showerror("Stock insuficiente", f"Solo hay {stock} unidades de {nombre}.")
            return

        subtotal = precio * cantidad
        self.carrito.append({
            "codigo": codigo,
            "nombre": nombre,
            "precio": precio,
            "cantidad": cantidad,
            "subtotal": subtotal
        })

        self.actualizar_tabla_carrito()

    def modificar_item_carrito(self):
        """Permite modificar la cantidad de un producto ya agregado al carrito."""
        sel = self.tree_carrito.selection()
        if not sel:
            messagebox.showwarning("Aviso", "Selecciona un producto del carrito para modificar.")
            return

        indice = self.tree_carrito.index(sel[0])
        item = self.carrito[indice]

        nueva_cant = simpledialog.askinteger(
            "Modificar Producto en Carrito",
            f"Producto: {item['nombre']}\nPrecio unitario: ${item['precio']:.2f}\n\nIngrese la nueva cantidad:",
            initialvalue=item["cantidad"],
            minvalue=1
        )
        if nueva_cant is None:
            return

        # Verificar stock disponible en la BD
        conn = sqlite3.connect(DB_NAME)
        cursor = conn.cursor()
        cursor.execute("SELECT stock FROM productos WHERE codigo=?", (item["codigo"],))
        row = cursor.fetchone()
        conn.close()

        stock_actual = row[0] if row else 0
        if nueva_cant > stock_actual:
            messagebox.showerror("Stock insuficiente", f"Solo hay {stock_actual} unidades disponibles de {item['nombre']}.")
            return

        item["cantidad"] = nueva_cant
        item["subtotal"] = item["precio"] * nueva_cant
        self.actualizar_tabla_carrito()

    def eliminar_item_carrito(self):
        """Quita un producto seleccionado del carrito."""
        sel = self.tree_carrito.selection()
        if not sel:
            messagebox.showwarning("Aviso", "Selecciona un producto del carrito para quitar.")
            return
        indice = self.tree_carrito.index(sel[0])
        del self.carrito[indice]
        self.actualizar_tabla_carrito()

    def actualizar_tabla_carrito(self):
        for item in self.tree_carrito.get_children():
            self.tree_carrito.delete(item)

        total = 0.0
        for p in self.carrito:
            self.tree_carrito.insert("", "end", values=(
                p["codigo"], p["nombre"], f"${p['precio']:.2f}", p["cantidad"], f"${p['subtotal']:.2f}"
            ))
            total += p["subtotal"]

        self.lbl_total.config(text=f"TOTAL: ${total:.2f}")

    def limpiar_carrito(self):
        self.carrito.clear()
        self.actualizar_tabla_carrito()

    def finalizar_venta(self):
        if not self.carrito:
            messagebox.showwarning("Carrito vacío", "Agrega al menos un producto antes de facturar.")
            return

        if not self.cliente_seleccionado:
            messagebox.showwarning("Sin cliente", "Selecciona un cliente registrado antes de facturar.")
            return

        total = sum(p["subtotal"] for p in self.carrito)
        metodo_pago = self.var_metodo_pago.get()

        # Confirmación de pago (Efectivo o Tarjeta)
        if metodo_pago == "Efectivo":
            confirmado = messagebox.askyesno(
                "Confirmar Pago en Efectivo",
                f"Total a cobrar: ${total:.2f}\nMétodo: EFECTIVO\n\n¿Confirmar que el pago en efectivo fue recibido?"
            )
        else:
            confirmado = messagebox.askyesno(
                "Confirmar Pago con Tarjeta",
                f"Total a cobrar: ${total:.2f}\nMétodo: TARJETA\n\n¿Confirmar que el pago con tarjeta fue aprobado?"
            )

        if not confirmado:
            messagebox.showinfo("Pago no confirmado", "La venta no se ha procesado ni se generó el ticket.")
            return

        dc = self.cliente_seleccionado
        cliente_resumen = f"{dc['nombre']} {dc['apellidos']} (DUI: {dc['dui']})"
        fecha = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        detalle_texto = (
            f"Cliente: {dc['nombre']} {dc['apellidos']}\n"
            f"DUI: {dc['dui']} | Tel: {dc['telefono']}\n"
            f"Dirección: {dc['direccion']}\n"
            f"Método de pago: {metodo_pago}\n"
            f"{'-'*30}\n"
            + "\n".join(
                [f"{p['cantidad']}x {p['nombre']} (${p['precio']:.2f}) = ${p['subtotal']:.2f}" for p in self.carrito]
            )
        )

        conn = sqlite3.connect(DB_NAME)
        cursor = conn.cursor()

        # Descontar del inventario
        for p in self.carrito:
            cursor.execute(
                "UPDATE productos SET stock = stock - ? WHERE codigo = ?",
                (p["cantidad"], p["codigo"])
            )

        # Guardar ticket (ruta temporal)
        cursor.execute(
            "INSERT INTO tickets (fecha, cliente, vendedor, total, detalle, ruta_pdf) VALUES (?, ?, ?, ?, ?, ?)",
            (fecha, cliente_resumen, self.usuario, total, detalle_texto, "")
        )
        ticket_id = cursor.lastrowid

        # Generar PDF con todos los datos del cliente
        ruta_pdf = generar_pdf_ticket(ticket_id, fecha, dc, self.usuario, metodo_pago, self.carrito, total)
        cursor.execute("UPDATE tickets SET ruta_pdf = ? WHERE id = ?", (ruta_pdf, ticket_id))

        conn.commit()
        conn.close()

        messagebox.showinfo("Venta Exitosa", f"Pago confirmado ({metodo_pago}).\nTicket #{ticket_id} guardado y PDF generado.")
        self.limpiar_carrito()
        self.cargar_productos_en_combobox()
        self.cargar_tabla_tickets()
        if self.rol == "admin":
            self.cargar_tabla_inventario()

        # Preguntar si desea abrir/imprimir el ticket
        if messagebox.askyesno("Imprimir / Ver Ticket", "¿Deseas abrir el ticket PDF para imprimirlo?"):
            abrir_o_imprimir_pdf(ruta_pdf)

    # --------------------------------------------------------------------------
    # PESTAÑA 2: CLIENTES
    # --------------------------------------------------------------------------
    def construir_tab_clientes(self):
        form = ttk.LabelFrame(self.tab_clientes, text="Registro de Clientes", padding=10)
        form.pack(fill="x", padx=10, pady=5)

        ttk.Label(form, text="Nombre:").grid(row=0, column=0, padx=5, pady=5, sticky="w")
        self.cli_nombre = ttk.Entry(form, width=25)
        self.cli_nombre.grid(row=0, column=1, padx=5, pady=5)

        ttk.Label(form, text="Apellidos:").grid(row=0, column=2, padx=5, pady=5, sticky="w")
        self.cli_apellidos = ttk.Entry(form, width=25)
        self.cli_apellidos.grid(row=0, column=3, padx=5, pady=5)

        ttk.Label(form, text="DUI (ej. 12345678-9):").grid(row=1, column=0, padx=5, pady=5, sticky="w")
        self.cli_dui = ttk.Entry(form, width=25)
        self.cli_dui.grid(row=1, column=1, padx=5, pady=5)

        ttk.Label(form, text="Teléfono:").grid(row=1, column=2, padx=5, pady=5, sticky="w")
        self.cli_telefono = ttk.Entry(form, width=25)
        self.cli_telefono.grid(row=1, column=3, padx=5, pady=5)

        ttk.Label(form, text="Dirección de residencia:").grid(row=2, column=0, padx=5, pady=5, sticky="w")
        self.cli_direccion = ttk.Entry(form, width=60)
        self.cli_direccion.grid(row=2, column=1, columnspan=3, padx=5, pady=5, sticky="w")

        btn_frame = ttk.Frame(self.tab_clientes, padding=5)
        btn_frame.pack(fill="x", padx=10)

        ttk.Button(btn_frame, text="➕ Agregar Cliente", command=self.agregar_cliente).pack(side="left", padx=5)
        if self.rol == "admin":
            ttk.Button(btn_frame, text="✏️ Modificar Seleccionado", command=self.modificar_cliente).pack(side="left", padx=5)
            ttk.Button(btn_frame, text="🗑️ Eliminar Seleccionado", command=self.eliminar_cliente).pack(side="left", padx=5)
        ttk.Button(btn_frame, text="🧹 Limpiar Campos", command=self.limpiar_campos_cli).pack(side="left", padx=5)

        cols = ("id", "nombre", "apellidos", "dui", "telefono", "direccion")
        self.tree_cli = ttk.Treeview(self.tab_clientes, columns=cols, show="headings", height=14)
        self.tree_cli.heading("id", text="ID")
        self.tree_cli.heading("nombre", text="Nombre")
        self.tree_cli.heading("apellidos", text="Apellidos")
        self.tree_cli.heading("dui", text="DUI")
        self.tree_cli.heading("telefono", text="Teléfono")
        self.tree_cli.heading("direccion", text="Dirección")
        self._centrar_columnas(self.tree_cli, cols)
        self.tree_cli.pack(fill="both", expand=True, padx=10, pady=5)

        self.tree_cli.bind("<<TreeviewSelect>>", self.seleccionar_cliente)

    def cargar_tabla_clientes(self):
        for item in self.tree_cli.get_children():
            self.tree_cli.delete(item)

        conn = sqlite3.connect(DB_NAME)
        cursor = conn.cursor()
        cursor.execute("SELECT id, nombre, apellidos, dui, telefono, direccion FROM clientes")
        for row in cursor.fetchall():
            self.tree_cli.insert("", "end", values=row)
        conn.close()

    def seleccionar_cliente(self, event):
        sel = self.tree_cli.selection()
        if not sel:
            return
        vals = self.tree_cli.item(sel[0])["values"]
        self.cli_nombre.delete(0, tk.END)
        self.cli_nombre.insert(0, vals[1])
        self.cli_apellidos.delete(0, tk.END)
        self.cli_apellidos.insert(0, vals[2])
        self.cli_dui.delete(0, tk.END)
        self.cli_dui.insert(0, vals[3])
        self.cli_telefono.delete(0, tk.END)
        self.cli_telefono.insert(0, vals[4])
        self.cli_direccion.delete(0, tk.END)
        self.cli_direccion.insert(0, vals[5])

    def limpiar_campos_cli(self):
        self.cli_nombre.delete(0, tk.END)
        self.cli_apellidos.delete(0, tk.END)
        self.cli_dui.delete(0, tk.END)
        self.cli_telefono.delete(0, tk.END)
        self.cli_direccion.delete(0, tk.END)

    def agregar_cliente(self):
        nombre = self.cli_nombre.get().strip()
        apellidos = self.cli_apellidos.get().strip()
        dui = self.cli_dui.get().strip()
        telefono = self.cli_telefono.get().strip()
        direccion = self.cli_direccion.get().strip()

        if not (nombre and apellidos and dui and telefono and direccion):
            messagebox.showwarning("Aviso", "Todos los campos del cliente son obligatorios.")
            return

        if not self._validar_dui_10(dui):
            messagebox.showerror(
                "DUI inválido",
                "El DUI debe tener exactamente 10 caracteres (9 números y 1 guion medio, ejemplo: 12345678-9)."
            )
            return

        try:
            conn = sqlite3.connect(DB_NAME)
            cursor = conn.cursor()
            cursor.execute(
                "INSERT INTO clientes (nombre, apellidos, dui, telefono, direccion) VALUES (?, ?, ?, ?, ?)",
                (nombre, apellidos, dui, telefono, direccion)
            )
            conn.commit()
            conn.close()
            self.cargar_tabla_clientes()
            self.cargar_clientes_en_combobox()
            self.limpiar_campos_cli()
            messagebox.showinfo("Éxito", "Cliente agregado correctamente.")
        except sqlite3.IntegrityError:
            messagebox.showerror("Error", "Ya existe un cliente registrado con ese DUI.")

    def modificar_cliente(self):
        sel = self.tree_cli.selection()
        if not sel:
            messagebox.showwarning("Aviso", "Selecciona un cliente de la tabla para modificar.")
            return
        cli_id = self.tree_cli.item(sel[0])["values"][0]

        nombre = self.cli_nombre.get().strip()
        apellidos = self.cli_apellidos.get().strip()
        dui = self.cli_dui.get().strip()
        telefono = self.cli_telefono.get().strip()
        direccion = self.cli_direccion.get().strip()

        if not (nombre and apellidos and dui and telefono and direccion):
            messagebox.showwarning("Aviso", "Todos los campos del cliente son obligatorios.")
            return

        if not self._validar_dui_10(dui):
            messagebox.showerror(
                "DUI inválido",
                "El DUI debe tener exactamente 10 caracteres (9 números y 1 guion medio, ejemplo: 12345678-9)."
            )
            return

        try:
            conn = sqlite3.connect(DB_NAME)
            cursor = conn.cursor()
            cursor.execute(
                "UPDATE clientes SET nombre=?, apellidos=?, dui=?, telefono=?, direccion=? WHERE id=?",
                (nombre, apellidos, dui, telefono, direccion, cli_id)
            )
            conn.commit()
            conn.close()
            self.cargar_tabla_clientes()
            self.cargar_clientes_en_combobox()
            messagebox.showinfo("Éxito", "Cliente modificado correctamente.")
        except sqlite3.IntegrityError:
            messagebox.showerror("Error", "Ya existe otro cliente con ese DUI.")

    def eliminar_cliente(self):
        sel = self.tree_cli.selection()
        if not sel:
            messagebox.showwarning("Aviso", "Selecciona un cliente para eliminar.")
            return
        cli_id = self.tree_cli.item(sel[0])["values"][0]

        if messagebox.askyesno("Confirmar", "¿Seguro que deseas eliminar este cliente?"):
            conn = sqlite3.connect(DB_NAME)
            cursor = conn.cursor()
            cursor.execute("DELETE FROM clientes WHERE id=?", (cli_id,))
            conn.commit()
            conn.close()
            self.cargar_tabla_clientes()
            self.cargar_clientes_en_combobox()
            self.limpiar_campos_cli()

    # --------------------------------------------------------------------------
    # PESTAÑA 3: INVENTARIO (SOLO ADMIN)
    # --------------------------------------------------------------------------
    def construir_tab_inventario(self):
        form = ttk.LabelFrame(self.tab_inventario, text="Gestión de Producto", padding=10)
        form.pack(fill="x", padx=10, pady=5)

        ttk.Label(form, text="Código:").grid(row=0, column=0, padx=5, pady=5)
        self.inv_codigo = ttk.Entry(form, width=15)
        self.inv_codigo.grid(row=0, column=1, padx=5, pady=5)

        ttk.Label(form, text="Nombre:").grid(row=0, column=2, padx=5, pady=5)
        self.inv_nombre = ttk.Entry(form, width=28)
        self.inv_nombre.grid(row=0, column=3, padx=5, pady=5)

        ttk.Label(form, text="Precio ($):").grid(row=1, column=0, padx=5, pady=5)
        self.inv_precio = ttk.Entry(form, width=15)
        self.inv_precio.grid(row=1, column=1, padx=5, pady=5)

        ttk.Label(form, text="Stock:").grid(row=1, column=2, padx=5, pady=5)
        self.inv_stock = ttk.Entry(form, width=15)
        self.inv_stock.grid(row=1, column=3, padx=5, pady=5, sticky="w")

        btn_frame = ttk.Frame(self.tab_inventario, padding=5)
        btn_frame.pack(fill="x", padx=10)

        ttk.Button(btn_frame, text="➕ Agregar Producto", command=self.agregar_producto).pack(side="left", padx=5)
        ttk.Button(btn_frame, text="✏️ Modificar Seleccionado", command=self.modificar_producto).pack(side="left", padx=5)
        ttk.Button(btn_frame, text="🗑️ Eliminar Seleccionado", command=self.eliminar_producto).pack(side="left", padx=5)
        ttk.Button(btn_frame, text="🧹 Limpiar Campos", command=self.limpiar_campos_inv).pack(side="left", padx=5)

        cols = ("id", "codigo", "nombre", "precio", "stock")
        self.tree_inv = ttk.Treeview(self.tab_inventario, columns=cols, show="headings", height=14)
        self.tree_inv.heading("id", text="ID")
        self.tree_inv.heading("codigo", text="Código")
        self.tree_inv.heading("nombre", text="Nombre")
        self.tree_inv.heading("precio", text="Precio ($)")
        self.tree_inv.heading("stock", text="Stock")
        self._centrar_columnas(self.tree_inv, cols)
        self.tree_inv.pack(fill="both", expand=True, padx=10, pady=5)

        self.tree_inv.bind("<<TreeviewSelect>>", self.seleccionar_producto_inv)

    def cargar_tabla_inventario(self):
        for item in self.tree_inv.get_children():
            self.tree_inv.delete(item)

        conn = sqlite3.connect(DB_NAME)
        cursor = conn.cursor()
        cursor.execute("SELECT id, codigo, nombre, precio, stock FROM productos")
        for row in cursor.fetchall():
            # Mostrar signo de dólar en la columna precio
            self.tree_inv.insert("", "end", values=(row[0], row[1], row[2], f"${row[3]:.2f}", row[4]))
        conn.close()

    def seleccionar_producto_inv(self, event):
        sel = self.tree_inv.selection()
        if not sel:
            return
        vals = self.tree_inv.item(sel[0])["values"]
        self.inv_codigo.delete(0, tk.END)
        self.inv_codigo.insert(0, vals[1])
        self.inv_nombre.delete(0, tk.END)
        self.inv_nombre.insert(0, vals[2])
        self.inv_precio.delete(0, tk.END)
        self.inv_precio.insert(0, str(vals[3]).replace("$", "").strip())
        self.inv_stock.delete(0, tk.END)
        self.inv_stock.insert(0, vals[4])

    def limpiar_campos_inv(self):
        self.inv_codigo.delete(0, tk.END)
        self.inv_nombre.delete(0, tk.END)
        self.inv_precio.delete(0, tk.END)
        self.inv_stock.delete(0, tk.END)

    def agregar_producto(self):
        codigo = self.inv_codigo.get().strip()
        nombre = self.inv_nombre.get().strip()
        try:
            precio = float(self.inv_precio.get().replace("$", "").strip())
            stock = int(self.inv_stock.get())
        except ValueError:
            messagebox.showerror("Error", "Precio y Stock deben ser números válidos.")
            return

        if not codigo or not nombre:
            messagebox.showwarning("Aviso", "Código y nombre son obligatorios.")
            return

        try:
            conn = sqlite3.connect(DB_NAME)
            cursor = conn.cursor()
            cursor.execute(
                "INSERT INTO productos (codigo, nombre, precio, stock) VALUES (?, ?, ?, ?)",
                (codigo, nombre, precio, stock)
            )
            conn.commit()
            conn.close()
            self.cargar_tabla_inventario()
            self.cargar_productos_en_combobox()
            self.limpiar_campos_inv()
            messagebox.showinfo("Éxito", "Producto agregado correctamente.")
        except sqlite3.IntegrityError:
            messagebox.showerror("Error", "Ya existe un producto con ese código.")

    def modificar_producto(self):
        sel = self.tree_inv.selection()
        if not sel:
            messagebox.showwarning("Aviso", "Selecciona un producto de la tabla para modificar.")
            return
        prod_id = self.tree_inv.item(sel[0])["values"][0]

        codigo = self.inv_codigo.get().strip()
        nombre = self.inv_nombre.get().strip()
        try:
            precio = float(self.inv_precio.get().replace("$", "").strip())
            stock = int(self.inv_stock.get())
        except ValueError:
            messagebox.showerror("Error", "Precio y Stock deben ser números válidos.")
            return

        conn = sqlite3.connect(DB_NAME)
        cursor = conn.cursor()
        cursor.execute(
            "UPDATE productos SET codigo=?, nombre=?, precio=?, stock=? WHERE id=?",
            (codigo, nombre, precio, stock, prod_id)
        )
        conn.commit()
        conn.close()

        self.cargar_tabla_inventario()
        self.cargar_productos_en_combobox()
        messagebox.showinfo("Éxito", "Producto modificado correctamente.")

    def eliminar_producto(self):
        sel = self.tree_inv.selection()
        if not sel:
            messagebox.showwarning("Aviso", "Selecciona un producto para eliminar.")
            return
        prod_id = self.tree_inv.item(sel[0])["values"][0]

        if messagebox.askyesno("Confirmar", "¿Seguro que deseas eliminar este producto?"):
            conn = sqlite3.connect(DB_NAME)
            cursor = conn.cursor()
            cursor.execute("DELETE FROM productos WHERE id=?", (prod_id,))
            conn.commit()
            conn.close()
            self.cargar_tabla_inventario()
            self.cargar_productos_en_combobox()
            self.limpiar_campos_inv()

    # --------------------------------------------------------------------------
    # PESTAÑA 4: GESTIÓN DE EMPLEADOS / USUARIOS (SOLO ADMIN)
    # --------------------------------------------------------------------------
    def _generar_numero_empleado(self, nombre_completo):
        """Genera código: 2 iniciales de los dos nombres + 4 números aleatorios."""
        partes = [p for p in nombre_completo.strip().split() if p]
        if len(partes) >= 2:
            iniciales = (partes[0][0] + partes[1][0]).upper()
        elif len(partes) == 1:
            iniciales = (partes[0][:2]).upper().ljust(2, "X")
        else:
            iniciales = "EM"
        numeros = "".join([str(random.randint(0, 9)) for _ in range(4)])
        return f"{iniciales}{numeros}"

    def construir_tab_empleados(self):
        form = ttk.LabelFrame(self.tab_empleados, text="Gestión de Empleados / Usuarios", padding=10)
        form.pack(fill="x", padx=10, pady=5)

        ttk.Label(form, text="Usuario:").grid(row=0, column=0, padx=5, pady=5, sticky="w")
        self.emp_usuario = ttk.Entry(form, width=18)
        self.emp_usuario.grid(row=0, column=1, padx=5, pady=5)

        ttk.Label(form, text="Contraseña:").grid(row=0, column=2, padx=5, pady=5, sticky="w")
        self.emp_clave = ttk.Entry(form, width=18)
        self.emp_clave.grid(row=0, column=3, padx=5, pady=5)

        ttk.Label(form, text="Rol:").grid(row=0, column=4, padx=5, pady=5, sticky="w")
        self.emp_rol = ttk.Combobox(form, values=["empleado", "admin"], width=12, state="readonly")
        self.emp_rol.current(0)
        self.emp_rol.grid(row=0, column=5, padx=5, pady=5)

        ttk.Label(form, text="Dos Nombres:").grid(row=1, column=0, padx=5, pady=5, sticky="w")
        self.emp_nombre_completo = ttk.Entry(form, width=18)
        self.emp_nombre_completo.grid(row=1, column=1, padx=5, pady=5)

        ttk.Label(form, text="DUI / ID (ej. 12345678-9):").grid(row=1, column=2, padx=5, pady=5, sticky="w")
        self.emp_identificacion = ttk.Entry(form, width=18)
        self.emp_identificacion.grid(row=1, column=3, padx=5, pady=5)

        ttk.Label(form, text="Teléfono:").grid(row=1, column=4, padx=5, pady=5, sticky="w")
        self.emp_telefono = ttk.Entry(form, width=15)
        self.emp_telefono.grid(row=1, column=5, padx=5, pady=5)

        ttk.Label(form, text="Dirección:").grid(row=2, column=0, padx=5, pady=5, sticky="w")
        self.emp_direccion = ttk.Entry(form, width=48)
        self.emp_direccion.grid(row=2, column=1, columnspan=3, padx=5, pady=5, sticky="w")

        ttk.Label(form, text="N° Empleado (Auto):").grid(row=2, column=4, padx=5, pady=5, sticky="w")
        self.emp_numero = ttk.Entry(form, width=15, state="readonly")
        self.emp_numero.grid(row=2, column=5, padx=5, pady=5)

        btn_frame = ttk.Frame(self.tab_empleados, padding=5)
        btn_frame.pack(fill="x", padx=10)

        ttk.Button(btn_frame, text="➕ Agregar Empleado", command=self.agregar_empleado).pack(side="left", padx=5)
        ttk.Button(btn_frame, text="✏️ Modificar Seleccionado", command=self.modificar_empleado).pack(side="left", padx=5)
        ttk.Button(btn_frame, text="🗑️ Eliminar Seleccionado", command=self.eliminar_empleado).pack(side="left", padx=5)
        ttk.Button(btn_frame, text="🧹 Limpiar Campos", command=self.limpiar_campos_emp).pack(side="left", padx=5)

        cols = ("id", "num_emp", "nombre", "usuario", "clave", "rol", "identificacion", "telefono", "direccion")
        self.tree_emp = ttk.Treeview(self.tab_empleados, columns=cols, show="headings", height=12)
        self.tree_emp.heading("id", text="ID")
        self.tree_emp.heading("num_emp", text="N° Emp.")
        self.tree_emp.heading("nombre", text="Nombres")
        self.tree_emp.heading("usuario", text="Usuario")
        self.tree_emp.heading("clave", text="Contraseña")
        self.tree_emp.heading("rol", text="Rol")
        self.tree_emp.heading("identificacion", text="Identificación")
        self.tree_emp.heading("telefono", text="Teléfono")
        self.tree_emp.heading("direccion", text="Dirección")
        self._centrar_columnas(self.tree_emp, cols)
        self.tree_emp.column("id", width=35, anchor="center")
        self.tree_emp.column("num_emp", width=75, anchor="center")
        self.tree_emp.column("rol", width=70, anchor="center")
        self.tree_emp.pack(fill="both", expand=True, padx=10, pady=5)

        self.tree_emp.bind("<<TreeviewSelect>>", self.seleccionar_empleado)

    def cargar_tabla_empleados(self):
        for item in self.tree_emp.get_children():
            self.tree_emp.delete(item)

        conn = sqlite3.connect(DB_NAME)
        cursor = conn.cursor()
        cursor.execute(
            """SELECT id, numero_empleado, nombre_completo, usuario, clave, rol, identificacion, telefono, direccion
               FROM usuarios"""
        )
        for row in cursor.fetchall():
            self.tree_emp.insert("", "end", values=row)
        conn.close()

    def seleccionar_empleado(self, event):
        sel = self.tree_emp.selection()
        if not sel:
            return
        vals = self.tree_emp.item(sel[0])["values"]
        self.emp_numero.config(state="normal")
        self.emp_numero.delete(0, tk.END)
        self.emp_numero.insert(0, vals[1])
        self.emp_numero.config(state="readonly")

        self.emp_nombre_completo.delete(0, tk.END)
        self.emp_nombre_completo.insert(0, vals[2])
        self.emp_usuario.delete(0, tk.END)
        self.emp_usuario.insert(0, vals[3])
        self.emp_clave.delete(0, tk.END)
        self.emp_clave.insert(0, vals[4])
        self.emp_rol.set(vals[5])
        self.emp_identificacion.delete(0, tk.END)
        self.emp_identificacion.insert(0, vals[6])
        self.emp_telefono.delete(0, tk.END)
        self.emp_telefono.insert(0, vals[7])
        self.emp_direccion.delete(0, tk.END)
        self.emp_direccion.insert(0, vals[8])

    def limpiar_campos_emp(self):
        self.emp_usuario.delete(0, tk.END)
        self.emp_clave.delete(0, tk.END)
        self.emp_rol.set("empleado")
        self.emp_nombre_completo.delete(0, tk.END)
        self.emp_identificacion.delete(0, tk.END)
        self.emp_telefono.delete(0, tk.END)
        self.emp_direccion.delete(0, tk.END)
        self.emp_numero.config(state="normal")
        self.emp_numero.delete(0, tk.END)
        self.emp_numero.config(state="readonly")

    def agregar_empleado(self):
        usuario = self.emp_usuario.get().strip()
        clave = self.emp_clave.get().strip()
        rol = self.emp_rol.get().strip()
        nombre_completo = self.emp_nombre_completo.get().strip()
        identificacion = self.emp_identificacion.get().strip()
        telefono = self.emp_telefono.get().strip()
        direccion = self.emp_direccion.get().strip()

        if not (usuario and clave and nombre_completo and identificacion and telefono and direccion):
            messagebox.showwarning("Aviso", "Todos los campos del empleado son obligatorios.")
            return

        if not self._validar_dui_10(identificacion):
            messagebox.showerror(
                "Identificación inválida",
                "El DUI / Identificación debe tener exactamente 10 caracteres (9 números y 1 guion medio, ejemplo: 12345678-9)."
            )
            return

        # Generar número de empleado automáticamente: 2 iniciales de los dos nombres + 4 números aleatorios
        numero_empleado = self._generar_numero_empleado(nombre_completo)

        try:
            conn = sqlite3.connect(DB_NAME)
            cursor = conn.cursor()
            cursor.execute(
                """INSERT INTO usuarios
                   (usuario, clave, rol, nombre_completo, identificacion, direccion, telefono, numero_empleado)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (usuario, clave, rol, nombre_completo, identificacion, direccion, telefono, numero_empleado)
            )
            conn.commit()
            conn.close()
            self.cargar_tabla_empleados()
            self.limpiar_campos_emp()
            messagebox.showinfo("Éxito", f"Empleado agregado correctamente.\nN° de empleado generado: {numero_empleado}")
        except sqlite3.IntegrityError:
            messagebox.showerror("Error", "Ya existe un usuario con ese nombre.")

    def modificar_empleado(self):
        sel = self.tree_emp.selection()
        if not sel:
            messagebox.showwarning("Aviso", "Selecciona un empleado de la tabla para modificar.")
            return
        emp_id = self.tree_emp.item(sel[0])["values"][0]

        usuario = self.emp_usuario.get().strip()
        clave = self.emp_clave.get().strip()
        rol = self.emp_rol.get().strip()
        nombre_completo = self.emp_nombre_completo.get().strip()
        identificacion = self.emp_identificacion.get().strip()
        telefono = self.emp_telefono.get().strip()
        direccion = self.emp_direccion.get().strip()

        if not (usuario and clave and nombre_completo and identificacion and telefono and direccion):
            messagebox.showwarning("Aviso", "Todos los campos del empleado son obligatorios.")
            return

        if not self._validar_dui_10(identificacion):
            messagebox.showerror(
                "Identificación inválida",
                "El DUI / Identificación debe tener exactamente 10 caracteres (9 números y 1 guion medio, ejemplo: 12345678-9)."
            )
            return

        try:
            conn = sqlite3.connect(DB_NAME)
            cursor = conn.cursor()
            cursor.execute(
                """UPDATE usuarios
                   SET usuario=?, clave=?, rol=?, nombre_completo=?, identificacion=?, telefono=?, direccion=?
                   WHERE id=?""",
                (usuario, clave, rol, nombre_completo, identificacion, telefono, direccion, emp_id)
            )
            conn.commit()
            conn.close()
            self.cargar_tabla_empleados()
            messagebox.showinfo("Éxito", "Empleado modificado correctamente.")
        except sqlite3.IntegrityError:
            messagebox.showerror("Error", "Ya existe otro usuario con ese nombre.")

    def eliminar_empleado(self):
        sel = self.tree_emp.selection()
        if not sel:
            messagebox.showwarning("Aviso", "Selecciona un empleado para eliminar.")
            return
        vals = self.tree_emp.item(sel[0])["values"]
        emp_id = vals[0]
        emp_usuario = vals[3]

        if emp_usuario == self.usuario:
            messagebox.showwarning("Aviso", "No puedes eliminar tu propio usuario en sesión.")
            return

        if messagebox.askyesno("Confirmar", f"¿Seguro que deseas eliminar al usuario '{emp_usuario}'?"):
            conn = sqlite3.connect(DB_NAME)
            cursor = conn.cursor()
            cursor.execute("DELETE FROM usuarios WHERE id=?", (emp_id,))
            conn.commit()
            conn.close()
            self.cargar_tabla_empleados()
            self.limpiar_campos_emp()

    # --------------------------------------------------------------------------
    # PESTAÑA 5: HISTORIAL DE TICKETS (Restringido para Empleado)
    # --------------------------------------------------------------------------
    def construir_tab_tickets(self):
        btn_bar = ttk.Frame(self.tab_tickets, padding=10)
        btn_bar.pack(fill="x")

        ttk.Button(btn_bar, text="👁️ Ver Detalle", command=self.ver_ticket_detalle).pack(side="left", padx=5)
        ttk.Button(btn_bar, text="🖨️ Abrir / Imprimir PDF", command=self.reimprimir_ticket).pack(side="left", padx=5)

        # Solo ADMIN puede modificar, eliminar o limpiar historial
        if self.rol == "admin":
            ttk.Button(btn_bar, text="✏️ Modificar Cliente", command=self.modificar_ticket).pack(side="left", padx=5)
            ttk.Button(btn_bar, text="🗑️ Eliminar Ticket", command=self.eliminar_ticket).pack(side="left", padx=5)
            ttk.Button(btn_bar, text="🧹 Limpiar Todo el Historial", command=self.limpiar_historial).pack(side="right", padx=5)

        cols = ("id", "fecha", "cliente", "vendedor", "total", "ruta_pdf")
        self.tree_tickets = ttk.Treeview(self.tab_tickets, columns=cols, show="headings", height=16)
        self.tree_tickets.heading("id", text="N° Ticket")
        self.tree_tickets.heading("fecha", text="Fecha")
        self.tree_tickets.heading("cliente", text="Cliente")
        self.tree_tickets.heading("vendedor", text="Vendedor")
        self.tree_tickets.heading("total", text="Total")
        self.tree_tickets.heading("ruta_pdf", text="Archivo PDF")
        self._centrar_columnas(self.tree_tickets, cols)
        self.tree_tickets.pack(fill="both", expand=True, padx=10, pady=5)

    def cargar_tabla_tickets(self):
        for item in self.tree_tickets.get_children():
            self.tree_tickets.delete(item)

        conn = sqlite3.connect(DB_NAME)
        cursor = conn.cursor()
        cursor.execute("SELECT id, fecha, cliente, vendedor, total, ruta_pdf FROM tickets ORDER BY id DESC")
        for row in cursor.fetchall():
            self.tree_tickets.insert("", "end", values=(
                row[0], row[1], row[2], row[3], f"${row[4]:.2f}", row[5]
            ))
        conn.close()

    def ver_ticket_detalle(self):
        sel = self.tree_tickets.selection()
        if not sel:
            messagebox.showwarning("Aviso", "Selecciona un ticket.")
            return
        ticket_id = self.tree_tickets.item(sel[0])["values"][0]

        conn = sqlite3.connect(DB_NAME)
        cursor = conn.cursor()
        cursor.execute("SELECT fecha, cliente, vendedor, total, detalle FROM tickets WHERE id=?", (ticket_id,))
        row = cursor.fetchone()
        conn.close()

        if row:
            info = (
                f"TICKET N° {ticket_id}\n"
                f"Fecha: {row[0]}\n"
                f"Cliente: {row[1]}\n"
                f"Vendedor: {row[2]}\n"
                f"{'-'*30}\n{row[4]}\n{'-'*30}\n"
                f"TOTAL: ${row[3]:.2f}"
            )
            messagebox.showinfo(f"Detalle Ticket #{ticket_id}", info)

    def reimprimir_ticket(self):
        sel = self.tree_tickets.selection()
        if not sel:
            messagebox.showwarning("Aviso", "Selecciona un ticket.")
            return
        ruta_pdf = self.tree_tickets.item(sel[0])["values"][5]
        abrir_o_imprimir_pdf(ruta_pdf)

    def modificar_ticket(self):
        sel = self.tree_tickets.selection()
        if not sel:
            messagebox.showwarning("Aviso", "Selecciona un ticket para modificar.")
            return
        ticket_id = self.tree_tickets.item(sel[0])["values"][0]
        cliente_actual = self.tree_tickets.item(sel[0])["values"][2]

        nuevo_cliente = simpledialog.askstring(
            "Modificar Ticket",
            f"Nuevo nombre de cliente para el Ticket #{ticket_id}:",
            initialvalue=cliente_actual
        )
        if nuevo_cliente:
            conn = sqlite3.connect(DB_NAME)
            cursor = conn.cursor()
            cursor.execute("UPDATE tickets SET cliente=? WHERE id=?", (nuevo_cliente.strip(), ticket_id))
            conn.commit()
            conn.close()
            self.cargar_tabla_tickets()
            messagebox.showinfo("Éxito", "Ticket actualizado.")

    def eliminar_ticket(self):
        sel = self.tree_tickets.selection()
        if not sel:
            messagebox.showwarning("Aviso", "Selecciona un ticket para eliminar.")
            return
        ticket_id = self.tree_tickets.item(sel[0])["values"][0]

        if messagebox.askyesno("Confirmar", f"¿Eliminar el Ticket #{ticket_id}?"):
            conn = sqlite3.connect(DB_NAME)
            cursor = conn.cursor()
            cursor.execute("DELETE FROM tickets WHERE id=?", (ticket_id,))
            conn.commit()
            conn.close()
            self.cargar_tabla_tickets()

    def limpiar_historial(self):
        if messagebox.askyesno("¡ATENCIÓN!", "¿Estás seguro de BORRAR TODO el historial de tickets?"):
            conn = sqlite3.connect(DB_NAME)
            cursor = conn.cursor()
            cursor.execute("DELETE FROM tickets")
            conn.commit()
            conn.close()
            self.cargar_tabla_tickets()
            messagebox.showinfo("Limpio", "Se ha limpiado todo el historial de tickets.")


# ==============================================================================
# 5. ARRANQUE DE LA APLICACIÓN
# ==============================================================================
def abrir_sistema_principal(usuario, rol):
    root = tk.Tk()
    SistemaFacturacion(root, usuario, rol)
    root.mainloop()


def iniciar_app():
    inicializar_db()
    root = tk.Tk()
    LoginWindow(root)
    root.mainloop()


if __name__ == "__main__":
    iniciar_app()