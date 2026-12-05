$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
Push-Location -LiteralPath $projectRoot
try {
    New-Item -ItemType Directory -Force -Path .local\work | Out-Null
    if (Get-Command g++ -ErrorAction SilentlyContinue) {
        & g++ -std=c++17 -Wall -Wextra -Werror -I. tests/test_protocol.cpp -o .local/work/parser_tests.exe
        if ($LASTEXITCODE -ne 0) { throw 'C++ compilation failed' }
    } else {
        $vswhere = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\Installer\vswhere.exe'
        $vsInstall = & $vswhere -latest -products '*' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
        if (-not $vsInstall) { throw 'Install g++ or Visual Studio C++ Build Tools' }
        $vcvars = Join-Path $vsInstall 'VC\Auxiliary\Build\vcvars64.bat'
        $commands = @(
            '@echo off',
            "set `"PATH=$(Split-Path -Parent $vswhere);%PATH%`"",
            "call `"$vcvars`" >nul",
            'if errorlevel 1 exit /b 1',
            'cl /nologo /std:c++17 /EHsc /W4 /I. tests\test_protocol.cpp /Fe:.local\work\parser_tests.exe /Fo:.local\work\parser_tests.obj'
        )
        Set-Content -LiteralPath .local\work\compile-host.cmd -Value $commands -Encoding ASCII
        & $env:ComSpec /d /c .local\work\compile-host.cmd
        if ($LASTEXITCODE -ne 0) { throw 'C++ compilation failed' }
    }
    & .\.local\work\parser_tests.exe
    if ($LASTEXITCODE -ne 0) { throw 'C++ tests failed' }
} finally {
    Pop-Location
}
