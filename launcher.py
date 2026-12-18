import customtkinter as ctk
from tkinter import messagebox

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("green")


class ZenLauncher(ctk.CTk):
    BG = "#101512"
    PANEL = "#171F1A"
    CARD = "#1D2921"
    GREEN = "#75D69A"
    MUTED = "#91A197"
    TEXT = "#E8F0EA"

    def __init__(self):
        super().__init__()
        self.title("Zen Launcher")
        self.geometry("1080x700")
        self.minsize(900, 600)
        self.configure(fg_color=self.BG)
        self.username = ctk.StringVar()
        self.version = ctk.StringVar(value="Latest release")
        self._build_ui()

    def _build_ui(self):
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        sidebar = ctk.CTkFrame(self, width=225, corner_radius=0, fg_color=self.PANEL)
        sidebar.grid(row=0, column=0, sticky="nsew")
        sidebar.grid_propagate(False)

        ctk.CTkLabel(sidebar, text="ZEN", text_color=self.GREEN,
                     font=ctk.CTkFont(size=30, weight="bold")).pack(anchor="w", padx=28, pady=(32, 0))
        ctk.CTkLabel(sidebar, text="MINECRAFT LAUNCHER", text_color=self.MUTED,
                     font=ctk.CTkFont(size=10, weight="bold")).pack(anchor="w", padx=30, pady=(0, 35))
        self._nav_button(sidebar, "⌂   Home", True, lambda: self._show_notice("Home"))
        self._nav_button(sidebar, "▤   Installations", False,
                         lambda: self._show_notice("Installations", "Version management will be added later."))
        self._nav_button(sidebar, "⚙   Settings", False,
                         lambda: self._show_notice("Settings", "Launcher settings will be added later."))
        ctk.CTkLabel(sidebar, text="ZEN LAUNCHER  •  ALPHA", text_color="#718078",
                     font=ctk.CTkFont(size=10)).pack(side="bottom", anchor="w", padx=25, pady=24)

        main = ctk.CTkFrame(self, fg_color="transparent")
        main.grid(row=0, column=1, sticky="nsew", padx=48, pady=42)
        main.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(main, text="Your Minecraft, your way.", text_color=self.TEXT,
                     font=ctk.CTkFont(size=29, weight="bold")).grid(row=0, column=0, sticky="w")
        ctk.CTkLabel(main, text="A calm, lightweight home for your Minecraft adventures.",
                     text_color=self.MUTED, font=ctk.CTkFont(size=13)).grid(
                         row=1, column=0, sticky="w", pady=(8, 30))

        hero = ctk.CTkFrame(main, fg_color=self.CARD, corner_radius=18, height=190)
        hero.grid(row=2, column=0, sticky="ew", pady=(0, 28))
        hero.grid_propagate(False)
        ctk.CTkLabel(hero, text="READY FOR YOUR NEXT WORLD?", text_color="#B9E4C7",
                     font=ctk.CTkFont(size=13, weight="bold")).pack(anchor="w", padx=28, pady=(35, 8))
        ctk.CTkLabel(hero, text="A fresh start is one click away.", text_color=self.TEXT,
                     font=ctk.CTkFont(size=23, weight="bold")).pack(anchor="w", padx=28)
        ctk.CTkLabel(hero, text="Your launcher space. Simple, clean, and yours.",
                     text_color=self.MUTED, font=ctk.CTkFont(size=12)).pack(anchor="w", padx=28, pady=(8, 0))

        profile = ctk.CTkFrame(main, fg_color=self.PANEL, corner_radius=18)
        profile.grid(row=3, column=0, sticky="ew")
        profile.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(profile, text="GAME PROFILE", text_color=self.GREEN,
                     font=ctk.CTkFont(size=11, weight="bold")).grid(
                         row=0, column=0, sticky="w", padx=25, pady=(23, 18))
        ctk.CTkLabel(profile, text="Player nickname", text_color=self.TEXT).grid(
            row=1, column=0, sticky="w", padx=25)
        ctk.CTkEntry(profile, textvariable=self.username, placeholder_text="Enter your Minecraft nickname",
                     height=42, fg_color="#111813", border_color="#34463A").grid(
                         row=2, column=0, sticky="ew", padx=25, pady=(7, 17))
        ctk.CTkLabel(profile, text="Minecraft version", text_color=self.TEXT).grid(
            row=3, column=0, sticky="w", padx=25)
        ctk.CTkOptionMenu(profile, variable=self.version,
                          values=["Latest release", "1.21.4", "1.20.1", "1.19.4"],
                          height=40, fg_color="#293B30", button_color="#365B43",
                          button_hover_color="#477454").grid(
                              row=4, column=0, sticky="ew", padx=25, pady=(7, 22))
        ctk.CTkButton(profile, text="PLAY", height=48, corner_radius=10,
                      fg_color=self.GREEN, hover_color="#5DBB81", text_color="#102016",
                      font=ctk.CTkFont(size=14, weight="bold"),
                      command=self._play_placeholder).grid(
                          row=5, column=0, sticky="ew", padx=25, pady=(0, 25))

        ctk.CTkLabel(main, text="Early preview • Minecraft installation and launch are not connected yet.",
                     text_color="#718078", font=ctk.CTkFont(size=10)).grid(
                         row=4, column=0, sticky="w", pady=(18, 0))

    def _nav_button(self, parent, label, active, command):
        ctk.CTkButton(parent, text=label, anchor="w", height=43, corner_radius=9,
                      fg_color="#26382C" if active else "transparent",
                      hover_color="#26382C", text_color=self.GREEN if active else self.MUTED,
                      command=command).pack(fill="x", padx=15, pady=4)

    def _show_notice(self, title, message=None):
        messagebox.showinfo(title, message or f"{title} screen is ready for future development.")

    def _play_placeholder(self):
        name = self.username.get().strip()
        if not name:
            messagebox.showwarning("Zen Launcher", "Enter your Minecraft nickname first.")
            return
        messagebox.showinfo(
            "Zen Launcher",
            f"Profile: {name}\nVersion: {self.version.get()}\n\n"
            "This is currently a UI prototype. Minecraft download, authentication, "
            "and game launching are not implemented yet."
        )


if __name__ == "__main__":
    ZenLauncher().mainloop()
