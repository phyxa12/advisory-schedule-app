# Build dan jalankan Jenkins CI/CD lokal untuk UAS Cloud Computing
# Port Jenkins UI: http://localhost:8081 (menghindari bentrok port 8080 milik Nginx aplikasi)
$ErrorActionPreference = "Stop"

$JenkinsDir = Split-Path -Parent $MyInvocation.MyCommand.Path
Write-Host "=== 1. Build image jenkins-uas:local ===" -ForegroundColor Cyan
docker build -t jenkins-uas:local $JenkinsDir

$existing = docker ps -a --filter "name=^jenkins-uas$" --format "{{.Names}}"
if ($existing) {
    Write-Host "=== Container jenkins-uas sudah ada — memulai ulang ===" -ForegroundColor Yellow
    docker rm -f jenkins-uas | Out-Null
}

Write-Host "=== 2. Jalankan Jenkins container di localhost:8081 ===" -ForegroundColor Cyan
docker run -d `
    --name jenkins-uas `
    -p 8081:8080 `
    -p 50000:50000 `
    --group-add 0 `
    -v jenkins-uas-home:/var/jenkins_home `
    -v /var/run/docker.sock:/var/run/docker.sock `
    --add-host=host.docker.internal:host-gateway `
    --restart unless-stopped `
    jenkins-uas:local

Write-Host "Menunggu Jenkins siap..." -ForegroundColor Cyan
for ($i = 1; $i -le 30; $i++) {
    $code = curl.exe -s -o NUL -w "%{http_code}" http://localhost:8081/login
    if ($code -eq "200" -or $code -eq "403") {
        Write-Host "Jenkins siap di http://localhost:8081" -ForegroundColor Green
        break
    }
    Start-Sleep -Seconds 2
}

Write-Host "`nInitial Admin Password (hanya untuk setup pertama):" -ForegroundColor Yellow
docker exec jenkins-uas cat /var/jenkins_home/secrets/initialAdminPassword 2>$null
Write-Host "`nCatatan Webhook: Jalankan 'ngrok http 8081' lalu daftarkan https://<domain-ngrok>/github-webhook/ di GitHub repo." -ForegroundColor Gray
