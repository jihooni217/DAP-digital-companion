#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <strsafe.h>
#include <wchar.h>

static WCHAR directory[32768];
static WCHAR pythonw[32768];
static WCHAR entry[32768];
static WCHAR command[32768];
// entry.py uses this code after displaying its own error.
static const DWORD reported_error = 20;

int WINAPI wWinMain(HINSTANCE instance, HINSTANCE previous, PWSTR arguments, int show)
{
    (void)instance;
    (void)previous;
    (void)arguments;
    (void)show;
    DWORD length = GetModuleFileNameW(NULL, directory, ARRAYSIZE(directory));
    WCHAR *separator = length && length < ARRAYSIZE(directory) ? wcsrchr(directory, L'\\') : NULL;
    if (!separator)
        goto failed;

    *separator = L'\0';
    if (FAILED(StringCchPrintfW(pythonw, ARRAYSIZE(pythonw), L"%ls\\runtime\\pythonw.exe", directory)) ||
        FAILED(StringCchPrintfW(entry, ARRAYSIZE(entry), L"%ls\\laptop\\entry.py", directory)) ||
        FAILED(StringCchPrintfW(command, ARRAYSIZE(command),
                                L"\"%ls\" -I -B \"%ls\"", pythonw, entry)) ||
        GetFileAttributesW(entry) == INVALID_FILE_ATTRIBUTES)
        goto failed;

    STARTUPINFOW startup = {0};
    PROCESS_INFORMATION process = {0};
    startup.cb = sizeof(startup);
    if (!CreateProcessW(pythonw, command, NULL, NULL, FALSE, 0, NULL, directory, &startup, &process))
        goto failed;

    CloseHandle(process.hThread);
    DWORD exit_code = 0;
    BOOL exited = WaitForSingleObject(process.hProcess, INFINITE) == WAIT_OBJECT_0 &&
                  GetExitCodeProcess(process.hProcess, &exit_code);
    CloseHandle(process.hProcess);
    if (!exited || (exit_code != 0 && exit_code != reported_error))
        goto failed;
    return (int)exit_code;

failed:
    MessageBoxW(NULL, L"ZIP 파일의 압축을 모두 풀고 한걸음.exe를 다시 열어 주세요.",
                L"한걸음 실행", MB_OK | MB_ICONERROR);
    return 1;
}
