# Code Quality MCP Server - Install Script (Windows)
# Usage:
#   .\install.ps1              Auto-detect and configure all clients
#   .\install.ps1 -Client cursor     Configure Cursor only
#   .\install.ps1 -Client claude     Configure Claude Desktop only
#   .\install.ps1 -Client claudecode Configure Claude Code only
#   .\install.ps1 -Client codex      Configure Codex only
#   .\install.ps1 -Client opencode   Configure OpenCode only
#   .\install.ps1 -Client trae       Configure Trae only
#   .\install.ps1 -Uninstall         Remove MCP config from all clients

param(
    [string]$Client = "auto",
    [switch]$Uninstall
)

$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$MCP_SCRIPT = Join-Path $env:USERPROFILE ".code-quality\mcp_server.py"

# Resolve Python to absolute path (avoids PATH issues in GUI apps like Claude Desktop)
$PYTHON_CMD = "python"
try {
    $resolvedPython = & python -c "import sys; print(sys.executable)" 2>&1
    if ($LASTEXITCODE -eq 0 -and (Test-Path $resolvedPython)) {
        $PYTHON_CMD = $resolvedPython.Trim()
    }
}
catch {}

function Write-Ok    { param($msg) Write-Host ("  OK: " + $msg) -ForegroundColor Green }
function Write-Warn  { param($msg) Write-Host ("  WARN: " + $msg) -ForegroundColor Yellow }
function Write-Err   { param($msg) Write-Host ("  FAIL: " + $msg) -ForegroundColor Red }
function Write-Info  { param($msg) Write-Host ("  " + $msg) -ForegroundColor Gray }

function Get-McpBlock {
    $script = $MCP_SCRIPT.Replace("\", "/")
    return @{
        command = $PYTHON_CMD
        args = @($script)
    }
}

function Add-McpToJson {
    param($FilePath, $ServerName)

    $dir = Split-Path $FilePath -Parent
    if (-not (Test-Path $dir)) {
        New-Item -ItemType Directory -Path $dir -Force | Out-Null
    }

    $mcpBlock = Get-McpBlock

    if (Test-Path $FilePath) {
        $rawText = [System.IO.File]::ReadAllText($FilePath, [System.Text.Encoding]::UTF8)
        $json = $rawText | ConvertFrom-Json

        $root = if ($json.PSObject.Properties.Name -contains "mcpServers") {
            "mcpServers"
        } elseif ($json.PSObject.Properties.Name -contains "mcp") {
            "mcp"
        } else {
            "mcpServers"
        }

        if (-not ($json.PSObject.Properties.Name -contains $root)) {
            $json | Add-Member -NotePropertyName $root -NotePropertyValue (New-Object PSObject)
        }

        if ($json.$root.PSObject.Properties.Name -contains $ServerName) {
            Write-Warn "$ServerName already configured in $FilePath"
            return
        }

        $json.$root | Add-Member -NotePropertyName $ServerName -NotePropertyValue (New-Object PSObject -Property $mcpBlock)
    }
    else {
        $json = @{
            mcpServers = @{
                $ServerName = $mcpBlock
            }
        }
    }

    $outText = $json | ConvertTo-Json -Depth 10
    [System.IO.File]::WriteAllText($FilePath, $outText, [System.Text.Encoding]::UTF8)
    Write-Ok "Configured $ServerName in $FilePath"
}

function Remove-McpFromJson {
    param($FilePath, $ServerName)

    if (-not (Test-Path $FilePath)) { return }

    $rawText = [System.IO.File]::ReadAllText($FilePath, [System.Text.Encoding]::UTF8)
    $json = $rawText | ConvertFrom-Json

    $changed = $false
    foreach ($root in @("mcpServers", "mcp")) {
        if ($json.PSObject.Properties.Name -contains $root) {
            if ($json.$root.PSObject.Properties.Name -contains $ServerName) {
                $json.$root.PSObject.Properties.Remove($ServerName)
                $changed = $true
            }
        }
    }

    if ($changed) {
        $outText = $json | ConvertTo-Json -Depth 10
        [System.IO.File]::WriteAllText($FilePath, $outText, [System.Text.Encoding]::UTF8)
        Write-Ok "Removed $ServerName from $FilePath"
    }
}

# ---------------------------------------------------------------------------
# Client definitions
# ---------------------------------------------------------------------------

$CLIENTS = @{
    cursor = @{
        name     = "Cursor MCP"
        config   = Join-Path $env:USERPROFILE ".cursor\mcp.json"
        detect   = { Test-Path (Join-Path $env:USERPROFILE ".cursor") }
        root     = "mcpServers"
    }
    claude = @{
        name     = "Claude Desktop"
        config   = if (Test-Path (Join-Path $env:APPDATA "Claude-3p")) {
                       Join-Path $env:APPDATA "Claude-3p\claude_desktop_config.json"
                   } else {
                       Join-Path $env:APPDATA "Claude\claude_desktop_config.json"
                   }
        detect   = { (Test-Path (Join-Path $env:APPDATA "Claude-3p")) -or (Test-Path (Join-Path $env:APPDATA "Claude")) }
        root     = "mcpServers"
    }
    claudecode = @{
        name     = "Claude Code"
        config   = $null  # uses CLI
        detect   = {
            try { $null = & claude --version 2>&1; $LASTEXITCODE -eq 0 } catch { $false }
        }
        root     = $null
    }
    codex = @{
        name     = "OpenAI Codex"
        config   = Join-Path $env:USERPROFILE ".codex\config.json"
        detect   = {
            try { $null = & codex --version 2>&1; $LASTEXITCODE -eq 0 } catch { $false }
        }
        root     = "mcpServers"
    }
    opencode = @{
        name     = "OpenCode"
        config   = Join-Path $env:USERPROFILE ".config\opencode\config.json"
        detect   = {
            try { $null = & opencode --version 2>&1; $LASTEXITCODE -eq 0 } catch { $false }
        }
        root     = "mcp"
    }
    trae = @{
        name     = "Trae IDE"
        config   = Join-Path $env:USERPROFILE ".trae\mcp.json"
        detect   = { Test-Path (Join-Path $env:USERPROFILE ".trae") }
        root     = "mcpServers"
    }
}

# ---------------------------------------------------------------------------
# Pre-flight & Deploy
# ---------------------------------------------------------------------------

Write-Host ""
Write-Host "============================================" -ForegroundColor Cyan
Write-Host "  Code Quality MCP - Install" -ForegroundColor Cyan
Write-Host "============================================" -ForegroundColor Cyan
Write-Host ""

try {
    $null = & python --version 2>&1
    Write-Ok "Python: $PYTHON_CMD"
}
catch {
    Write-Err "Python not found"
    exit 1
}

if (-not $Uninstall) {
    # Install Python dependencies
    foreach ($pkg in @("lizard", "mcp")) {
        $installed = & pip show $pkg 2>&1
        if ($LASTEXITCODE -eq 0) { Write-Ok "$pkg already installed" }
        else {
            Write-Info "Installing $pkg ..."
            & pip install $pkg 2>&1 | Out-Null
            if ($LASTEXITCODE -eq 0) { Write-Ok "$pkg installed" }
            else { Write-Err "$pkg install failed"; exit 1 }
        }
    }

    # Optional: jscpd
    try {
        $null = & jscpd --version 2>&1
        if ($LASTEXITCODE -eq 0) { Write-Ok "jscpd available" }
        else { throw "not found" }
    }
    catch {
        try {
            $null = & npm --version 2>&1
            if ($LASTEXITCODE -eq 0) {
                Write-Info "Installing jscpd (optional) ..."
                & npm install -g jscpd 2>&1 | Out-Null
                if ($LASTEXITCODE -eq 0) { Write-Ok "jscpd installed" }
                else { Write-Warn "jscpd install failed (optional)" }
            }
            else { Write-Info "jscpd skipped (no Node.js)" }
        }
        catch { Write-Info "jscpd skipped (no Node.js)" }
    }

    # Deploy core files
    $CodeQualityDir = Join-Path $env:USERPROFILE ".code-quality"
    if (-not (Test-Path $CodeQualityDir)) { New-Item -ItemType Directory -Path $CodeQualityDir -Force | Out-Null }
    Copy-Item (Join-Path $ScriptDir "src\core.py") (Join-Path $CodeQualityDir "core.py") -Force
    Copy-Item (Join-Path $ScriptDir "src\mcp_server.py") (Join-Path $CodeQualityDir "mcp_server.py") -Force
    Copy-Item (Join-Path $ScriptDir "config\code-quality.json") (Join-Path $CodeQualityDir "code-quality.json") -Force
    Write-Ok "Core files deployed to $CodeQualityDir"
}

# ---------------------------------------------------------------------------
# Execute
# ---------------------------------------------------------------------------

$targetClients = @()
if ($Client -eq "auto") {
    foreach ($key in $CLIENTS.Keys) {
        $def = $CLIENTS[$key]
        if (& $def.detect) {
            $targetClients += $key
        }
    }
    if ($targetClients.Count -eq 0) {
        Write-Warn "No supported AI clients detected."
        Write-Host "Available: cursor, claude, claudecode, codex, opencode, trae" -ForegroundColor Gray
        Write-Host "Use: .\install.ps1 -Client <name>" -ForegroundColor Gray
        exit 0
    }
    Write-Info "Detected clients: $($targetClients -join ', ')"
}
else {
    if (-not $CLIENTS.ContainsKey($Client)) {
        Write-Err "Unknown client: $Client"
        Write-Host "Available: cursor, claude, claudecode, codex, opencode, trae" -ForegroundColor Gray
        exit 1
    }
    $targetClients = @($Client)
}

Write-Host ""

# Skill directory mapping (SKILL.md is universal format)
# Claude Desktop uses internal plugin path; Claude Code uses ~/.claude/skills/
function Get-ClaudeDesktopSkillDir {
    # Claude Desktop requires UI upload; return null
    return $null
}

$SKILL_DIRS = @{
    cursor     = Join-Path $env:USERPROFILE ".cursor\skills\code-quality"
    claude     = $null  # resolved dynamically
    claudecode = Join-Path $env:USERPROFILE ".claude\skills\code-quality"
    codex      = Join-Path $env:USERPROFILE ".codex\skills\code-quality"
    opencode   = Join-Path $env:USERPROFILE ".config\opencode\skills\code-quality"
    trae       = Join-Path $env:USERPROFILE ".trae\skills\code-quality"
}

$SrcSkill = Join-Path $ScriptDir "config\skills\code-quality\SKILL.md"

function Resolve-SkillDir {
    param($ClientKey)
    if ($ClientKey -eq "claude") { return Get-ClaudeDesktopSkillDir }
    return $SKILL_DIRS[$ClientKey]
}

function Deploy-Skill {
    param($ClientKey)
    # Claude Desktop requires manual upload via UI
    if ($ClientKey -eq "claude") {
        $zipPath = Join-Path ([Environment]::GetFolderPath("Desktop")) "code-quality-skill.zip"
        $srcDir = Join-Path $ScriptDir "config\skills\code-quality"
        Compress-Archive -Path $srcDir -DestinationPath $zipPath -Force
        Write-Ok "Skill zip created: Desktop\code-quality-skill.zip"
        Write-Info "Claude Desktop requires manual upload:"
        Write-Info "  Settings > Customize > Skills > Upload Skill"
        Write-Info "  Select file on Desktop: code-quality-skill.zip"
        return
    }
    $skillDir = Resolve-SkillDir $ClientKey
    if (-not $skillDir) { return }
    if (Test-Path $SrcSkill) {
        if (-not (Test-Path $skillDir)) { New-Item -ItemType Directory -Path $skillDir -Force | Out-Null }
        Copy-Item $SrcSkill (Join-Path $skillDir "SKILL.md") -Force
        Write-Ok "Deployed skill: /code-quality"
    }
}

function Remove-Skill {
    param($ClientKey)
    if ($ClientKey -eq "claude") {
        $zipPath = Join-Path ([Environment]::GetFolderPath("Desktop")) "code-quality-skill.zip"
        if (Test-Path $zipPath) { Remove-Item $zipPath -Force }
        Write-Info "Claude Desktop: remove skill via Settings > Customize > Skills"
        return
    }
    $skillDir = Resolve-SkillDir $ClientKey
    if ($skillDir -and (Test-Path $skillDir)) {
        Remove-Item $skillDir -Recurse -Force
        Write-Ok "Removed skill: /code-quality"
    }
}

foreach ($key in $targetClients) {
    $def = $CLIENTS[$key]
    Write-Host "--- $($def.name) ---" -ForegroundColor Cyan

    if ($Uninstall) {
        if ($key -eq "claudecode") {
            try {
                & claude mcp remove code-quality 2>&1 | Out-Null
                Write-Ok "Removed code-quality from Claude Code"
            }
            catch {
                Write-Warn "Could not remove from Claude Code"
            }
        }
        elseif ($def.config) {
            Remove-McpFromJson -FilePath $def.config -ServerName "code-quality"
        }
        Remove-Skill -ClientKey $key
    }
    else {
        if ($key -eq "claudecode") {
            $script = $MCP_SCRIPT.Replace("\", "/")
            $existing = & claude mcp list 2>&1
            if ($existing -match "code-quality") {
                Write-Warn "Already configured"
            }
            else {
                try {
                    & claude mcp add code-quality -- $PYTHON_CMD $script 2>&1 | Out-Null
                    Write-Ok "Added code-quality to Claude Code"
                }
                catch {
                    Write-Err "Failed to add to Claude Code: $_"
                    Write-Info "Manual: claude mcp add code-quality -- python $script"
                }
            }
        }
        elseif ($key -eq "opencode") {
            # OpenCode uses different structure with "type" field
            $dir = Split-Path $def.config -Parent
            if (-not (Test-Path $dir)) {
                New-Item -ItemType Directory -Path $dir -Force | Out-Null
            }
            $script = $MCP_SCRIPT.Replace("\", "/")
            if (Test-Path $def.config) {
                $rawText = [System.IO.File]::ReadAllText($def.config, [System.Text.Encoding]::UTF8)
                $json = $rawText | ConvertFrom-Json
            }
            else {
                $json = @{}
            }
            $mcpSection = @{
                type = "stdio"
                command = $PYTHON_CMD
                args = @($script)
            }
            if (-not ($json.PSObject.Properties.Name -contains "mcp")) {
                $json | Add-Member -NotePropertyName "mcp" -NotePropertyValue (New-Object PSObject)
            }
            if ($json.mcp.PSObject.Properties.Name -contains "code-quality") {
                Write-Warn "code-quality already configured in $($def.config)"
            }
            else {
                $json.mcp | Add-Member -NotePropertyName "code-quality" -NotePropertyValue (New-Object PSObject -Property $mcpSection)
                $outText = $json | ConvertTo-Json -Depth 10
                [System.IO.File]::WriteAllText($def.config, $outText, [System.Text.Encoding]::UTF8)
                Write-Ok "Configured code-quality in $($def.config)"
            }
        }
        else {
            Add-McpToJson -FilePath $def.config -ServerName "code-quality"
        }
        Deploy-Skill -ClientKey $key
    }
}

Write-Host ""
if (-not $Uninstall) {
    Write-Host "============================================" -ForegroundColor Green
    Write-Host "  Install complete!" -ForegroundColor Green
    Write-Host "============================================" -ForegroundColor Green
    Write-Host ""
    Write-Host "Restart your AI client to activate." -ForegroundColor Gray
    Write-Host "MCP Server: $MCP_SCRIPT" -ForegroundColor Gray
    Write-Host ""
}
else {
    $cqDir = Split-Path $MCP_SCRIPT -Parent
    if (Test-Path $cqDir) {
        Remove-Item $cqDir -Recurse -Force
        Write-Ok "Removed $cqDir"
    }
    Write-Host "Uninstall complete." -ForegroundColor Green
}
