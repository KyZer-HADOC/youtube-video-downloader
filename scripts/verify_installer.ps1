param(
    [Parameter(Mandatory = $true)]
    [string] $InstallerPath,

    [Parameter(Mandatory = $true)]
    [string] $SourcePath
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$installer = (Resolve-Path -LiteralPath $InstallerPath).Path
$sourceRoot = (Resolve-Path -LiteralPath $SourcePath).Path.TrimEnd([char]92)
$smokeRoot = Join-Path $env:RUNNER_TEMP "KyZer-YouBe-Installer-Smoke-Test"
$installRoot = Join-Path $smokeRoot "PreviousInstall"
$userDataRoot = Join-Path $smokeRoot "UserData"
$uninstallKey = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\{C1A6E9AA-BB0F-4D2B-95A5-78E442F065A3}_is1"
$installSentinel = Join-Path $installRoot "KEEP_EXISTING_INSTALL_DATA.txt"
$userDataSentinel = Join-Path $userDataRoot "settings.json"
$logPath = Join-Path $smokeRoot "installer.log"

try {
    if (Test-Path -LiteralPath $smokeRoot) {
        Remove-Item -LiteralPath $smokeRoot -Recurse -Force
    }

    New-Item -ItemType Directory -Path $installRoot -Force | Out-Null
    New-Item -ItemType Directory -Path $userDataRoot -Force | Out-Null

    # Emulate the uninstall registry record written by a previous per-user Inno Setup install.
    New-Item -Path $uninstallKey -Force | Out-Null
    New-ItemProperty -Path $uninstallKey -Name "Inno Setup: App Path" -Value $installRoot -PropertyType String -Force | Out-Null
    New-ItemProperty -Path $uninstallKey -Name "InstallLocation" -Value ($installRoot + "\") -PropertyType String -Force | Out-Null
    New-ItemProperty -Path $uninstallKey -Name "DisplayName" -Value "KyZer YouBe" -PropertyType String -Force | Out-Null

    Set-Content -LiteralPath $installSentinel -Value "This existing install file must survive." -NoNewline
    Set-Content -LiteralPath $userDataSentinel -Value '{"user_data":"must_survive"}' -NoNewline

    # Do not pass /DIR: the update must discover and reuse the previous install folder itself.
    $arguments = '/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /LOG="' + $logPath + '"'
    $process = Start-Process -FilePath $installer -ArgumentList $arguments -Wait -PassThru
    if ($process.ExitCode -ne 0) {
        $details = if (Test-Path -LiteralPath $logPath) { Get-Content -LiteralPath $logPath -Tail 60 | Out-String } else { "No installer log was created." }
        throw "Silent update test failed with exit code $($process.ExitCode). $details"
    }

    if (-not (Test-Path -LiteralPath $installSentinel) -or
        (Get-Content -LiteralPath $installSentinel -Raw) -ne "This existing install file must survive.") {
        throw "Update removed or changed an existing file in the installation folder."
    }
    if (-not (Test-Path -LiteralPath $userDataSentinel) -or
        (Get-Content -LiteralPath $userDataSentinel -Raw) -ne '{"user_data":"must_survive"}') {
        throw "Update removed or changed existing user settings data."
    }

    $sourceFiles = @(Get-ChildItem -LiteralPath $sourceRoot -Recurse -File)
    if ($sourceFiles.Count -lt 1) {
        throw "The PyInstaller source folder is empty."
    }

    $verified = 0
    foreach ($sourceFile in $sourceFiles) {
        $relativePath = $sourceFile.FullName.Substring($sourceRoot.Length).TrimStart([char[]]@([char]92, [char]47))
        $installedFile = Join-Path $installRoot $relativePath
        if (-not (Test-Path -LiteralPath $installedFile -PathType Leaf)) {
            throw "Update omitted a packaged file: $relativePath"
        }

        $sourceHash = (Get-FileHash -LiteralPath $sourceFile.FullName -Algorithm SHA256).Hash
        $installedHash = (Get-FileHash -LiteralPath $installedFile -Algorithm SHA256).Hash
        if ($sourceHash -ne $installedHash) {
            throw "Update extraction hash mismatch: $relativePath"
        }
        $verified++
    }

    Write-Host "Update install verified: $verified files match source SHA-256."
    Write-Host "Existing install-directory file survived."
    Write-Host "Existing user-data sentinel survived."
    Write-Host "Previous installation directory was reused without /DIR."
}
finally {
    if (Test-Path -LiteralPath $smokeRoot) {
        Remove-Item -LiteralPath $smokeRoot -Recurse -Force
    }
    if (Test-Path -LiteralPath $uninstallKey) {
        Remove-Item -LiteralPath $uninstallKey -Recurse -Force
    }
}
