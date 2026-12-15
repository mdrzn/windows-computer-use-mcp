# SPDX-License-Identifier: AGPL-3.0-only
"""Run the Windows consent dialog in a dedicated GUI process."""

import json
import sys


def approve_operation(label, name, args):
    """Show the exact JSON in a read-only scrollable area. Never log the arguments."""
    import tkinter as tk
    from tkinter.scrolledtext import ScrolledText

    window = tk.Tk()
    approved = False
    try:
        window.title("Windows MCP | One-time permission")
        window.attributes("-topmost", True)
        tk.Label(
            window, text=f"Allow {label} to run {name} once?", font=("Segoe UI", 13, "bold")
        ).pack(padx=18, pady=10)
        tk.Label(window, text="Review all arguments. This can affect both desktops.").pack()
        body = ScrolledText(window, width=82, height=14, wrap="char")
        body.insert("1.0", json.dumps(args, indent=2, ensure_ascii=True, allow_nan=False))
        body.configure(state="disabled")
        body.pack(padx=15, pady=10, expand=True, fill="both")

        def yes():
            nonlocal approved
            approved = True
            window.quit()

        buttons = tk.Frame(window)
        buttons.pack(pady=12)
        deny = tk.Button(buttons, text="Deny", width=18, command=window.quit)
        deny.pack(side="left", padx=8)
        tk.Button(buttons, text="Allow once", width=18, command=yes).pack(side="left", padx=8)
        window.protocol("WM_DELETE_WINDOW", window.quit)
        window.bind("<Escape>", lambda event: window.quit())
        window.after(60000, window.quit)
        deny.focus_set()
        window.mainloop()
    finally:
        window.destroy()
    return approved


if __name__ == "__main__":
    if approve_operation(*json.load(sys.stdin)):
        print("approved", flush=True)
