param(
    [string]$StackName = "ai-pr-review",
    [string]$Region = "ap-east-1"
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$HtmlFile = Join-Path $RepoRoot "frontend\index.html"

if (-not (Test-Path $HtmlFile)) {
    Write-Error "frontend/index.html not found at $HtmlFile"
    exit 1
}

$Outputs = aws cloudformation describe-stacks `
    --stack-name $StackName `
    --region $Region `
    --query "Stacks[0].Outputs" `
    --output json | ConvertFrom-Json

$Bucket = ($Outputs | Where-Object { $_.OutputKey -eq "DashboardBucketName" }).OutputValue
$DistId = ($Outputs | Where-Object { $_.OutputKey -eq "DashboardDistributionId" }).OutputValue
$DashUrl = ($Outputs | Where-Object { $_.OutputKey -eq "DashboardUrl" }).OutputValue

if (-not $Bucket) {
    Write-Error "DashboardBucketName output not found on stack '$StackName'. Deploy backend/template.yaml first."
    exit 1
}

Write-Host "Uploading frontend/index.html to s3://$Bucket/index.html ..."
aws s3 cp $HtmlFile "s3://$Bucket/index.html" `
    --region $Region `
    --content-type "text/html; charset=utf-8" `
    --cache-control "max-age=60"
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

if ($DistId) {
    Write-Host "Invalidating CloudFront cache for /index.html ..."
    aws cloudfront create-invalidation `
        --distribution-id $DistId `
        --paths "/index.html" | Out-Null
}

Write-Host "Done! Dashboard URL: $DashUrl"
