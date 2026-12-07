<#
.SYNOPSIS
Generate a local Android release keystore for signing SmartAssist-release.apk.
Never commit *.jks / *.keystore files or passwords to Git.
#>
param(
    [string]$OutFile = "$PSScriptRoot\..\frontend\android\app\smartassist-release.jks",
    [string]$Alias = "smartassist",
    [string]$DName = "CN=SmartAssist, OU=Mobile, O=SmartAssist, L=Local, ST=NA, C=US"
)

$jdkKeytool = "C:\Users\admin\AppData\Local\jdk-21\jdk-21.0.13.1+2\bin\keytool.exe"
if (-not (Test-Path $jdkKeytool)) {
    $jdkKeytool = "keytool"
}

if (Test-Path $OutFile) {
    Write-Host "Keystore already exists at $OutFile. Delete it first if you want to regenerate."
    exit 0
}

Write-Host "Generating release keystore at $OutFile ..."
& $jdkKeytool -genkey -v -keystore $OutFile -alias $Alias -keyalg RSA -keysize 2048 -validity 10000 -dname $DName
if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
}

Write-Host ""
Write-Host "Done. Set these environment variables before building a signed release APK:"
Write-Host "  `$env:RELEASE_STORE_FILE = `"$((Resolve-Path $OutFile).Path)`""
Write-Host "  `$env:RELEASE_KEY_ALIAS = `"$Alias`""
Write-Host "  `$env:RELEASE_STORE_PASSWORD = `"...`""
Write-Host "  `$env:RELEASE_KEY_PASSWORD = `"...`""
