#include <CoreFoundation/CoreFoundation.h>
#include <CoreText/CoreText.h>
#include <Python.h>
#include <limits.h>
#include <mach-o/dyld.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static void set_bundle_path(const char *variable, const char *contents,
                            const char *relative, int replace)
{
    char path[PATH_MAX];
    if (snprintf(path, sizeof(path), "%s/%s", contents, relative) >= sizeof(path) ||
        setenv(variable, path, replace) != 0) {
        fprintf(stderr, "Unable to initialize %s\n", variable);
        exit(1);
    }
}

static void register_reading_fonts(const char *contents)
{
    const char *names[] = {"Roboto.ttf", "Roboto-Italic.ttf",
                           "RobotoSerif.ttf", "RobotoSerif-Italic.ttf"};
    for (size_t i = 0; i < sizeof(names) / sizeof(*names); i++) {
        char path[PATH_MAX];
        int length = snprintf(path, sizeof(path), "%s/Resources/share/fonts/%s",
                              contents, names[i]);
        if (length < 0 || length >= sizeof(path)) {
            continue;
        }
        CFURLRef url = CFURLCreateFromFileSystemRepresentation(
            kCFAllocatorDefault, (const UInt8 *)path, length, false);
        if (url) {
            CTFontManagerRegisterFontsForURL(url, kCTFontManagerScopeProcess, NULL);
            CFRelease(url);
        }
    }
}

static void use_preferred_languages(void)
{
    if (getenv("LANGUAGE")) {
        return;
    }
    CFArrayRef preferred = CFLocaleCopyPreferredLanguages();
    if (!preferred) {
        return;
    }
    CFStringRef joined = CFStringCreateByCombiningStrings(
        kCFAllocatorDefault, preferred, CFSTR(":"));
    CFRelease(preferred);
    if (joined) {
        char value[1024];
        if (CFStringGetCString(joined, value, sizeof(value), kCFStringEncodingUTF8)) {
            setenv("LANGUAGE", value, 0);
        }
        CFRelease(joined);
    }
}

int main(int argc, char **argv)
{
    char launcher[PATH_MAX], contents[PATH_MAX];
    uint32_t length = sizeof(launcher);
    if (_NSGetExecutablePath(launcher, &length) != 0 || !realpath(launcher, contents)) {
        fputs("Unable to find the Bible app bundle\n", stderr);
        return 1;
    }
    *strrchr(contents, '/') = '\0'; /* Contents/MacOS */
    *strrchr(contents, '/') = '\0'; /* Contents */
    set_bundle_path("PYTHONHOME", contents, "Resources/python", 1);
    set_bundle_path("GI_TYPELIB_PATH", contents, "Resources/girepository-1.0", 1);
    set_bundle_path("GIO_EXTRA_MODULES", contents, "Resources/gio-modules", 1);
    set_bundle_path("GSETTINGS_SCHEMA_DIR", contents, "Resources/share/glib-2.0/schemas", 1);
    set_bundle_path("XDG_DATA_DIRS", contents, "Resources/share", 1);
    set_bundle_path("BIBLE_SHAREDIR", contents, "Resources/share", 1);
    set_bundle_path("BIBLE_LOCALEDIR", contents, "Resources/share/locale", 1);
    set_bundle_path("BIBLE_OSIS2MOD", contents, "MacOS/osis2mod", 1);
    set_bundle_path("SSL_CERT_FILE", contents, "Resources/cert.pem", 0);
    setenv("PYTHONNOUSERSITE", "1", 1);
    setenv("PYTHONSAFEPATH", "1", 1);
    setenv("PYTHONDONTWRITEBYTECODE", "1", 1);
    unsetenv("PYTHONPATH");
    unsetenv("PYTHONEXECUTABLE");
    unsetenv("__PYVENV_LAUNCHER__");
    use_preferred_languages();

    // Keep sys.executable usable by the existing isolated Python workers.
    if (argc > 1 && !strcmp(argv[1], "-m")) {
        return Py_BytesMain(argc, argv);
    }
    register_reading_fonts(contents);
    if (argc > 1 && !strcmp(argv[1], "-c")) {
        return Py_BytesMain(argc, argv);
    }
    char **arguments = calloc(argc + 3, sizeof(*arguments));
    if (!arguments) {
        return 1;
    }
    arguments[0] = argv[0];
    arguments[1] = "-m";
    arguments[2] = "bible";
    for (int i = 1; i < argc; i++) {
        arguments[i + 2] = argv[i];
    }
    int status = Py_BytesMain(argc + 2, arguments);
    free(arguments);
    return status;
}
