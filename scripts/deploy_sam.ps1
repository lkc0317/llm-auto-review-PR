param(
    [string]$StackName = "ai-pr-review",
    [string]$Region = "ap-east-1",
    [switch]$SkipBuild,
    [switch]$DryRun
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$EnvFile = Join-Path $RepoRoot ".env"
$TemplateFile = Join-Path $RepoRoot "backend\template.yaml"

if (-not (Test-Path $EnvFile)) {
    Write-Error ".env not found at $EnvFile. Copy .env.example to .env and fill in the required values."
    exit 1
}

# Load .env into a local hashtable without printing secret values
$Config = @{}
foreach ($line in Get-Content $EnvFile -Encoding UTF8) {
    $trimmed = $line.Trim()
    if (-not $trimmed -or $trimmed.StartsWith("#") -or -not $trimmed.Contains("=")) {
        continue
    }
    $parts = $trimmed.Split("=", 2)
    $key = $parts[0].Trim()
    $val = $parts[1].Trim()
    if ($val.Length -ge 2 -and (($val.StartsWith('"') -and $val.EndsWith('"')) -or ($val.StartsWith("'") -and $val.EndsWith("'")))) {
        $val = $val.Substring(1, $val.Length - 2)
    }
    $Config[$key] = $val
}

$Required = @("LLM_API_KEY", "GITHUB_APP_ID", "GITHUB_APP_PRIVATE_KEY", "GITHUB_WEBHOOK_SECRET")
$Missing = $Required | Where-Object { -not $Config.ContainsKey($_) -or [string]::IsNullOrWhiteSpace($Config[$_]) }
if ($Missing) {
    Write-Error ("Missing required keys in .env: " + ($Missing -join ", "))
    exit 1
}

$BaseUrl = if ($Config["LLM_BASE_URL"]) { $Config["LLM_BASE_URL"] } else { "https://api.deepseek.com" }
$Model = if ($Config["LLM_MODEL"]) { $Config["LLM_MODEL"] } else { "deepseek-flash" }
$Language = if ($Config["REVIEW_LANGUAGE"]) { $Config["REVIEW_LANGUAGE"] } else { "zh-TW" }
$MaxDiff = if ($Config["MAX_DIFF_CHARS"]) { $Config["MAX_DIFF_CHARS"] } else { "12000" }
$MaxOut = if ($Config["MAX_OUTPUT_TOKENS"]) { $Config["MAX_OUTPUT_TOKENS"] } else { "3000" }

if ($DryRun) {
    Write-Host "[DryRun] All required keys present in .env (values hidden)."
    Write-Host "[DryRun] Stack=$StackName Region=$Region Model=$Model Language=$Language MaxDiff=$MaxDiff MaxOut=$MaxOut"
    exit 0
}

if (-not $SkipBuild) {
    Write-Host "Running sam build..."
    sam build --template $TemplateFile
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

Write-Host "Deploying stack '$StackName' to '$Region' (secrets passed securely without logging)..."
$Params = @(
    "GithubWebhookSecret=$($Config['GITHUB_WEBHOOK_SECRET'])",
    "GithubAppId=$($Config['GITHUB_APP_ID'])",
    "GithubAppPrivateKey=$($Config['GITHUB_APP_PRIVATE_KEY'])",
    "LlmApiKey=$($Config['LLM_API_KEY'])",
    "LlmBaseUrl=$BaseUrl",
    "LlmModel=$Model",
    "ReviewLanguage=$Language",
    "MaxDiffChars=$MaxDiff",
    "MaxOutputTokens=$MaxOut"
)

$BuiltTemplate = Join-Path $RepoRoot ".aws-sam\build\template.yaml"
if (-not (Test-Path $BuiltTemplate)) {
    $BuiltTemplate = $TemplateFile
}

sam deploy `
    --template $BuiltTemplate `
    --stack-name $StackName `
    --region $Region `
    --capabilities CAPABILITY_IAM `
    --resolve-s3 `
    --no-confirm-changeset `
    --parameter-overrides $Params
