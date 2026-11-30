param([switch]$SelfTest)

$ErrorActionPreference = 'Stop'
$env:PYTHONIOENCODING = 'utf-8'
$root = $PSScriptRoot
$backend = Join-Path $root 'backend'
$runner = Join-Path $backend 'scripts\run_d3_integration.py'

Write-Host '===================================='
Write-Host ' AlgoVerse · D3 真实 Qwen 联调'
Write-Host '===================================='
Write-Host '模型：qwen-flash  服务：阿里云百炼'

try {
    $python = (Get-Command python -ErrorAction Stop).Source
    if (-not (Test-Path -LiteralPath $runner)) { throw '联调脚本不存在' }
    Push-Location $backend
    try {
        & $python $runner --check | Out-Null
        if ($LASTEXITCODE -ne 0) { throw '运行环境不完整。请在仓库根目录执行 python -m pip install -e ./backend[dev]' }
        if ($SelfTest) {
            & $python $runner --self-test
            exit $LASTEXITCODE
        }

        Write-Host '请粘贴完整的 API Key 密钥值（不是密钥 ID 或 AccessKey ID）；输入时不会显示字符。'
        $secure = Read-Host '请输入你的 Qwen API Key' -AsSecureString
        if ($null -eq $secure -or $secure.Length -eq 0) {
            Write-Host 'BLOCKED：未输入 API Key。'
            exit 2
        }
        $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
        try {
            $env:QWEN_API_KEY = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr).Trim()
        } finally {
            [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)
        }
        if (-not $env:QWEN_API_KEY) {
            Write-Host 'BLOCKED：未输入有效的 API Key。'
            exit 2
        }
        $env:QWEN_BASE_URL = 'https://dashscope.aliyuncs.com/compatible-mode/v1'
        $env:QWEN_MODEL = 'qwen-flash'
        Write-Host '[1/5] 环境检查通过'
        & $python $runner --run
        exit $LASTEXITCODE
    } finally {
        Remove-Item Env:QWEN_API_KEY -ErrorAction SilentlyContinue
        Pop-Location
    }
} catch {
    Write-Host ('BLOCKED：' + $_.Exception.Message)
    exit 2
}
