# Automated Installer for DaVinci Dialog Cut (Windows)
# Supports Google Antigravity, Claude Code, Codex, Cursor, Windsurf, and Universal (~/.agents/skills)

$ErrorActionPreference = "Stop"

Write-Host "==========================================================" -ForegroundColor Cyan
Write-Host " Installing DaVinci Dialog Cut Skill for AI Assistants" -ForegroundColor Cyan
Write-Host "==========================================================" -ForegroundColor Cyan

$SkillRoot = Split-Path -Parent $MyInvocation.MyCommand.Definition
$SkillName = "davinchi-dilog-cut"

$Targets = @(
    @{ Name = "Universal Agents (~/.agents)"; Base = (Join-Path $HOME ".agents"); Dest = (Join-Path $HOME ".agents\skills\$SkillName"); CreateIfMissing = $true },
    @{ Name = "Google Antigravity (~/.gemini)"; Base = (Join-Path $HOME ".gemini"); Dest = (Join-Path $HOME ".gemini\config\skills\$SkillName"); CreateIfMissing = $false },
    @{ Name = "Claude Code (~/.claude)"; Base = (Join-Path $HOME ".claude"); Dest = (Join-Path $HOME ".claude\skills\$SkillName"); CreateIfMissing = $false },
    @{ Name = "OpenAI Codex (~/.codex)"; Base = (Join-Path $HOME ".codex"); Dest = (Join-Path $HOME ".codex\skills\$SkillName"); CreateIfMissing = $false },
    @{ Name = "Cursor (~/.cursor)"; Base = (Join-Path $HOME ".cursor"); Dest = (Join-Path $HOME ".cursor\skills\$SkillName"); CreateIfMissing = $false },
    @{ Name = "Windsurf (~/.codeium/windsurf)"; Base = (Join-Path $HOME ".codeium\windsurf"); Dest = (Join-Path $HOME ".codeium\windsurf\skills\$SkillName"); CreateIfMissing = $false }
)

$CopyItems = @("SKILL.md", "scripts", "requirements.txt", "README.md", "LICENSE")

foreach ($t in $Targets) {
    if ($t.CreateIfMissing -or (Test-Path $t.Base)) {
        try {
            New-Item -ItemType Directory -Path $t.Dest -Force | Out-Null
            foreach ($item in $CopyItems) {
                $src = Join-Path $SkillRoot $item
                if (Test-Path $src) {
                    Copy-Item -Path $src -Destination $t.Dest -Recurse -Force
                }
            }
            Write-Host "[OK] Installed for $($t.Name): $($t.Dest)" -ForegroundColor Green
        } catch {
            Write-Warning "Could not install for $($t.Name): $_"
        }
    } else {
        Write-Host "[SKIP] $($t.Name) not detected." -ForegroundColor Yellow
    }
}

Write-Host ""
Write-Host "Done! Make sure Python dependencies are installed:" -ForegroundColor Cyan
Write-Host "  pip install -r `"$SkillRoot\requirements.txt`"" -ForegroundColor White
