#include <Python.h>
#include <stdlib.h>
#include <wchar.h>
#include <windows.h>
#include <shellapi.h>

#define PATH_SIZE 32768

static wchar_t root[PATH_SIZE];

static void fail(void)
{
    MessageBoxW(NULL, L"Bible could not initialize its Windows runtime.",
                L"Bible", MB_OK | MB_ICONERROR);
    exit(1);
}

static void bundle_path(wchar_t *target, const wchar_t *relative)
{
    int length = swprintf(target, PATH_SIZE, L"%ls\\%ls", root, relative);
    if (length < 0 || length >= PATH_SIZE) {
        fail();
    }
}

static void environment(const wchar_t *variable, const wchar_t *relative)
{
    wchar_t path[PATH_SIZE];
    bundle_path(path, relative);
    if (_wputenv_s(variable, path) != 0) {
        fail();
    }
}

static void register_reading_fonts(void)
{
    const wchar_t *names[] = {L"Roboto.ttf", L"Roboto-Italic.ttf",
                              L"RobotoSerif.ttf", L"RobotoSerif-Italic.ttf"};
    for (size_t i = 0; i < sizeof(names) / sizeof(*names); i++) {
        wchar_t relative[256], path[PATH_SIZE];
        swprintf(relative, 256, L"share\\fonts\\bible-study\\%ls", names[i]);
        bundle_path(path, relative);
        AddFontResourceExW(path, FR_PRIVATE, NULL);
    }
}

static int run(int argc, wchar_t **argv)
{
    if (!SetDefaultDllDirectories(LOAD_LIBRARY_SEARCH_DEFAULT_DIRS)) {
        fail();
    }
    wchar_t executable[PATH_SIZE];
    DWORD length = GetModuleFileNameW(NULL, executable, PATH_SIZE);
    if (!length || length >= PATH_SIZE) {
        fail();
    }
    wcscpy(root, executable);
    wchar_t *bin = wcsrchr(root, L'\\');
    if (!bin) {
        fail();
    }
    *bin = L'\0';
    bin = wcsrchr(root, L'\\');
    if (!bin) {
        fail();
    }
    *bin = L'\0';
    // Resolve resources from the launcher and keep imports outside the bundle disabled.
    environment(L"BIBLE_SHAREDIR", L"share");
    environment(L"BIBLE_LOCALEDIR", L"share\\locale");
    environment(L"BIBLE_OSIS2MOD", L"bin\\osis2mod.exe");
    environment(L"GI_TYPELIB_PATH", L"lib\\girepository-1.0");
    environment(L"GIO_MODULE_DIR", L"lib\\gio\\modules");
    environment(L"GSETTINGS_SCHEMA_DIR", L"share\\glib-2.0\\schemas");
    environment(L"XDG_DATA_DIRS", L"share");
    if (!_wgetenv(L"SSL_CERT_FILE")) {
        environment(L"SSL_CERT_FILE", L"etc\\ssl\\certs\\ca-bundle.crt");
    }

    if (argc == 1 || !wcscmp(argv[1], L"-c")) {
        register_reading_fonts();
    }
    PyConfig configuration;
    PyConfig_InitIsolatedConfig(&configuration);
    // The isolated defaults leave argv unparsed. Bible's workers use -m.
    configuration.parse_argv = 1;
    configuration.buffered_stdio = 0;
    configuration.write_bytecode = 0;
    PyStatus status = PyConfig_SetString(&configuration, &configuration.home, root);
    if (!PyStatus_Exception(status)) {
        status = PyConfig_SetString(&configuration, &configuration.program_name, executable);
    }
    if (!PyStatus_Exception(status)) {
        status = PyConfig_SetArgv(&configuration, argc, argv);
    }
    // sys.executable also launches the existing search and conversion workers.
    if (!PyStatus_Exception(status) && argc == 1) {
        status = PyConfig_SetString(&configuration, &configuration.run_module, L"bible");
    }
    if (!PyStatus_Exception(status)) {
        status = Py_InitializeFromConfig(&configuration);
    }
    PyConfig_Clear(&configuration);
    if (PyStatus_Exception(status)) {
        Py_ExitStatusException(status);
    }
    return Py_RunMain();
}

int WINAPI wWinMain(HINSTANCE instance, HINSTANCE previous, LPWSTR command,
                    int show)
{
    (void)instance;
    (void)previous;
    (void)command;
    (void)show;
    int argc;
    wchar_t **argv = CommandLineToArgvW(GetCommandLineW(), &argc);
    if (!argv) {
        fail();
    }
    int result = run(argc, argv);
    LocalFree(argv);
    return result;
}
