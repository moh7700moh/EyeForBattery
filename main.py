import asyncio
import subprocess
import flet as ft

alerted = set()

def pick_icon(name, connected=True, is_pc=False):
    if is_pc:
        return ft.Icons.LAPTOP
    if not connected:
        return ft.Icons.BLUETOOTH_DISABLED

    lower = name.lower()
    if any(k in lower for k in ("headphone", "airpod", "bud", "headset", "wh-", "wf-", "bose", "jbl", "beats")):
        return ft.Icons.HEADPHONES
    if "mouse" in lower or "mx master" in lower:
        return ft.Icons.MOUSE
    if "keyboard" in lower or "keychron" in lower:
        return ft.Icons.KEYBOARD
    if any(k in lower for k in ("controller", "gamepad", "xbox", "dualsense", "dualshock", "wireless controller")):
        return ft.Icons.SPORTS_ESPORTS
    if any(k in lower for k in ("phone", "iphone", "galaxy", "pixel", "honor", "redmi", "poco")):
        return ft.Icons.SMARTPHONE
    if "watch" in lower:
        return ft.Icons.WATCH
    return ft.Icons.BLUETOOTH_CONNECTED

def get_upower_batteries():
    pc_bat = None
    bt_bats = {}
    try:
        paths = subprocess.check_output(["upower", "-e"], text=True).splitlines()
        for path in paths:
            if "line_power" in path or "DisplayDevice" in path:
                continue

            info = subprocess.check_output(["upower", "-i", path], text=True)
            data = {}
            for line in info.splitlines():
                if ":" in line:
                    k, v = line.split(":", 1)
                    data[k.strip()] = v.strip()

            if "percentage" not in data:
                continue

            pct = int(data["percentage"].replace("%", ""))
            plugged = data.get("state", "").lower() in ("charging", "fully-charged")

            if "BAT" in path:
                pc_bat = {"id": path, "name": "This Linux PC", "pct": pct, "plugged": plugged}
            else:
                serial = data.get("serial", "").upper()
                if not serial and "dev_" in path:
                    serial = path.split("dev_")[-1].replace("_", ":").upper()
                if serial:
                    bt_bats[serial] = {"pct": pct, "plugged": plugged}
    except Exception as e:
        print("UPower error:", e)
    return pc_bat, bt_bats

def get_paired_bluetooth():
    devices = []
    try:
        out = subprocess.check_output(["bluetoothctl", "devices", "Paired"], text=True)
        for line in out.splitlines():
            parts = line.split(" ", 2)
            if len(parts) == 3 and parts[0] == "Device":
                mac = parts[1].upper()
                name = parts[2]
                info = subprocess.check_output(["bluetoothctl", "info", mac], text=True)
                connected = "Connected: yes" in info
                devices.append({"mac": mac, "name": name, "connected": connected})
    except Exception as e:
        print("Bluetoothctl error:", e)
    return devices

async def main(page: ft.Page):
    page.title = "EyeForBattery"
    page.window.width = 720
    page.window.height = 640
    page.theme_mode = ft.ThemeMode.DARK
    page.padding = 24
    page.horizontal_alignment = ft.CrossAxisAlignment.CENTER

    cards = ft.Column(spacing=12, scroll=ft.ScrollMode.AUTO, expand=True)
    alerts = ft.Switch(label="Low-Battery Alerts (< 20%)", value=True)
    status_lbl = ft.Text("", size=12, color=ft.Colors.GREY_400)

    async def toggle_bt(mac, connect):
        action = "connect" if connect else "disconnect"
        status_lbl.value = f"{'Connecting to' if connect else 'Disconnecting'} {mac}..."
        page.update()

        proc = await asyncio.create_subprocess_exec(
            "bluetoothctl", action, mac,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL
        )
        await proc.wait()
        await asyncio.sleep(1.5)
        status_lbl.value = ""
        refresh()

    def build_card(title, subtitle, icon, color, pct=None, mac=None, connected=False):
        right_controls = []
        if pct is not None:
            prefix = "~" if mac else ""
            right_controls.append(ft.Text(f"{prefix}{pct}%", size=20, weight=ft.FontWeight.BOLD, color=color))

        if mac:
            btn_text = "Disconnect" if connected else "Connect"
            btn_color = ft.Colors.RED_400 if connected else ft.Colors.BLUE_400
            right_controls.append(
                ft.OutlinedButton(
                    btn_text,
                    style=ft.ButtonStyle(color=btn_color),
                    on_click=lambda e, m=mac, c=not connected: page.run_task(toggle_bt, m, c)
                )
            )

        body = [
            ft.Row([
                ft.Row([
                    ft.Icon(icon, color=color, size=26),
                    ft.Column([
                        ft.Text(title, size=16, weight=ft.FontWeight.BOLD),
                        ft.Text(subtitle, size=12, color=ft.Colors.GREY_400),
                    ], spacing=2)
                ]),
                ft.Row(right_controls, spacing=10)
            ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN)
        ]

        if pct is not None:
            body.append(ft.ProgressBar(value=pct / 100, color=color, height=6, border_radius=4))

        return ft.Container(
            padding=16,
            border_radius=12,
            bgcolor=ft.Colors.SURFACE_CONTAINER_HIGHEST,
            content=ft.Column(body, spacing=10)
        )

    def refresh(e=None):
        cards.controls.clear()
        pc_bat, bt_bats = get_upower_batteries()
        bt_devices = get_paired_bluetooth()

        if pc_bat:
            color = ft.Colors.GREEN_400 if pc_bat["plugged"] else (ft.Colors.RED_400 if pc_bat["pct"] <= 20 else ft.Colors.BLUE_400)
            sub = "Charging" if pc_bat["plugged"] else "On Battery"
            cards.controls.append(build_card(pc_bat["name"], sub, pick_icon("", is_pc=True), color, pc_bat["pct"]))

        bt_devices.sort(key=lambda x: not x["connected"])
        for dev in bt_devices:
            mac = dev["mac"]
            connected = dev["connected"]
            bat_info = bt_bats.get(mac)

            if connected and bat_info:
                pct = bat_info["pct"]
                plugged = bat_info["plugged"]
                color = ft.Colors.GREEN_400 if plugged else (ft.Colors.RED_400 if pct <= 20 else ft.Colors.BLUE_400)
                sub = "Charging" if plugged else ("Low Battery" if pct <= 20 else "Connected")

                if alerts.value and not plugged and pct <= 20 and mac not in alerted:
                    subprocess.Popen(["notify-send", f"Low Battery: {dev['name']}", f"{pct}% remaining"])
                    alerted.add(mac)
                elif plugged or pct > 20:
                    alerted.discard(mac)
            elif connected:
                pct = None
                color = ft.Colors.BLUE_400
                sub = "Connected (No battery sensor)"
            else:
                pct = None
                color = ft.Colors.GREY_500
                sub = "Disconnected"

            icon = pick_icon(dev["name"], connected=connected)
            cards.controls.append(build_card(dev["name"], sub, icon, color, pct, mac, connected))

        if not cards.controls:
            cards.controls.append(ft.Text("No battery or paired Bluetooth devices found.", color=ft.Colors.GREY_500))

        page.update()

    async def auto_loop():
        while True:
            refresh()
            await asyncio.sleep(15)

    main_container = ft.Container(
        width=680,
        expand=True,
        content=ft.Column([
            ft.Row([
                ft.Row([
                    ft.Icon(ft.Icons.REMOVE_RED_EYE, color=ft.Colors.BLUE_400, size=28),
                    ft.Text("EyeForBattery", size=24, weight=ft.FontWeight.BOLD),
                ]),
                ft.IconButton(icon=ft.Icons.REFRESH, on_click=refresh)
            ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
            ft.Row([alerts, status_lbl], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
            ft.Divider(),
            cards
        ], expand=True)
    )

    page.add(main_container)
    page.run_task(auto_loop)

ft.run(main)
