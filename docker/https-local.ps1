$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot -Parent)
$openssl = Join-Path $env:ProgramFiles 'Git\usr\bin\openssl.exe'
if (!(Test-Path $openssl)) { $openssl = (Get-Command openssl).Source }
if ((Test-Path .tls/eme.key) -or (Test-Path .tls/eme.crt)) { throw 'Dossier .tls existant. Conserver les anciens fichiers avant renouvellement.' }
New-Item -ItemType Directory -Force -Path .tls | Out-Null
& icacls .tls /inheritance:r /grant:r "$([System.Security.Principal.WindowsIdentity]::GetCurrent().Name):(OI)(CI)F" '*S-1-5-18:(OI)(CI)F' | Out-Null
if ($LASTEXITCODE) { throw 'Permissions TLS' }
Set-Content -Path .tls/req.cnf -Encoding ascii -Value "[req]`ndistinguished_name = dn`n[dn]"
& $openssl req -config .tls/req.cnf -x509 -newkey rsa:3072 -nodes -sha256 -days 365 -subj '/CN=eme.localhost/O=e-ME Docker' -addext 'subjectAltName=DNS:eme.localhost,DNS:localhost,IP:127.0.0.1' -addext 'basicConstraints=critical,CA:FALSE' -addext 'keyUsage=critical,digitalSignature,keyEncipherment' -addext 'extendedKeyUsage=serverAuth' -keyout .tls/eme.key -out .tls/eme.crt
if ($LASTEXITCODE) { throw 'Generation TLS' }
& $openssl x509 -in .tls/eme.crt -noout -dates -fingerprint -sha256
