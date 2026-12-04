"""Check the native ABI and framework window before selecting an installer."""

import ctypes
import sys

import gi


def main() -> None:
    """Prove Python, GTK/PyGObject and patched SWORD run together on Win32."""
    assert sys.platform == "win32"
    gi.require_version("Gtk", "4.0")
    gi.require_version("Adw", "1")
    from gi.repository import Adw, Gdk, Gio, GLib
    import Sword

    assert Sword.VerseKey("Jn.3.16").getOSISRef() == "John.3.16"
    assert hasattr(ctypes.PyDLL(Sword._Sword.__file__), "bible_register_source_index")
    print("PASS: native SWORD and the source index registrar", flush=True)
    assert Gio.TlsBackend.get_default().supports_tls()
    app = Adw.Application(application_id="io.github.icfmp.Bible.Feasibility")
    mapped = []

    def activate(application):
        window = Adw.ApplicationWindow(application=application, title="Bible Windows feasibility")
        window.present()

        def verify():
            mapped.append(window.get_mapped())
            application.quit()
            return False

        GLib.timeout_add(800, verify)

    app.connect("activate", activate)
    assert app.run([]) == 0
    assert mapped == [True]
    display = Gdk.Display.get_default()
    assert "Win32" in type(display).__name__
    print("PASS: mapped a native GTK/libadwaita window with GDK Win32", flush=True)


if __name__ == "__main__":
    main()
