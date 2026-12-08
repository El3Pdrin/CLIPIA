# Instala no Claude Code (global, todos os projetos/chats):
#   - RTK            (github.com/rtk-ai/rtk)
#   - context-mode   (github.com/mksglu/context-mode)
#   - headroom skill (github.com/roman-ryzenadvanced/headroom-skill)
# Uso: clique com o botao direito > "Executar com PowerShell", ou:
#   powershell -ExecutionPolicy Bypass -File .\instalar-skills-claude.ps1
# Depois, feche e abra o Claude de novo.

$ErrorActionPreference = 'Stop'
$wg = '--accept-source-agreements', '--accept-package-agreements', '--silent', '--disable-interactivity', '-e'

function Install-Pkg($id) {
    Write-Host "== Instalando $id" -ForegroundColor Cyan
    winget install --id $id @wg
    # codigo -1978335189 = ja instalado; ignora
}

Install-Pkg 'Git.Git'
Install-Pkg 'OpenJS.NodeJS'
Install-Pkg 'Python.Python.3.12'
Install-Pkg 'rtk-ai.rtk'

# Recarrega o PATH nesta janela
$env:Path = [Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' + [Environment]::GetEnvironmentVariable('Path', 'User')

$claude = Join-Path $HOME '.claude'
New-Item -ItemType Directory -Force (Join-Path $claude 'skills') | Out-Null

# 1) RTK: hook global no Claude Code
Write-Host '== Configurando RTK' -ForegroundColor Cyan
rtk init -g --auto-patch --no-trust-filters

# 2) headroom skill
Write-Host '== Instalando skill headroom' -ForegroundColor Cyan
$tmp = Join-Path $env:TEMP ('headroom-' + [guid]::NewGuid())
git clone --depth 1 https://github.com/roman-ryzenadvanced/headroom-skill.git $tmp
$dst = Join-Path $claude 'skills\headroom'
if (Test-Path $dst) { Remove-Item -Recurse -Force $dst }
New-Item -ItemType Directory -Force $dst | Out-Null
foreach ($item in 'SKILL.md', 'AGENTS.md', 'scripts', 'prompts', 'docs', 'LICENSE', 'NOTICE') {
    Copy-Item -Recurse (Join-Path $tmp $item) $dst
}
Remove-Item -Recurse -Force $tmp

# 3) context-mode: marketplace + plugin habilitado no settings.json
Write-Host '== Habilitando plugin context-mode' -ForegroundColor Cyan
$settings = Join-Path $claude 'settings.json'
if (-not (Test-Path $settings)) { '{}' | Out-File -Encoding ascii $settings }
$js = @'
const fs=require('fs');const p=process.argv[1];
const s=JSON.parse(fs.readFileSync(p,'utf8').replace(/^﻿/,''));
s.extraKnownMarketplaces=Object.assign({},s.extraKnownMarketplaces,{"context-mode":{source:{source:"github",repo:"mksglu/context-mode"}}});
s.enabledPlugins=Object.assign({},s.enabledPlugins,{"context-mode@context-mode":true});
fs.writeFileSync(p,JSON.stringify(s,null,2));
'@
node -e $js $settings

# 4) Instrucao global para usar sempre
$md = Join-Path $claude 'CLAUDE.md'
if (-not (Test-Path $md) -or -not (Select-String -Path $md -Pattern 'skill `headroom`' -Quiet)) {
    Add-Content -Encoding utf8 $md @'

# Economia de tokens (sempre ativo)
- Use sempre a skill `headroom` (~/.claude/skills/headroom): comprima saidas grandes antes de usa-las e mantenha respostas enxutas.
- Prefira as ferramentas do plugin context-mode para ler arquivos grandes, rodar comandos com muita saida e buscar.

# Modo de execucao direta (preferencia do usuario)
- Execute; nao relate. Sem relatorios, resumos, planos, introducoes ou encerramentos. Ao terminar: confirmacao curta ("Concluido.") ou so o resultado pedido; se falhar, so o impedimento.
- Economia maxima de tokens: ler so o trecho necessario, sem buscas/outputs redundantes, sem repetir codigo.
- Usar headroom, context-mode e RTK quando ativos; se nao estiverem, usar alternativas sem interromper. Nunca fingir que estao ativos.
- Nao criar arquivos/pastas/docs/temporarios nem instalar dependencias sem necessidade real.
- Nao pedir aprovacao de etapas ja incluidas no pedido; perguntar so em ambiguidade impeditiva ou risco relevante.
- Preservar o projeto: so as alteracoes pedidas, sem refatorar ou remover recursos.
'@
}

Write-Host ''
Write-Host 'Pronto! Feche e abra o Claude de novo.' -ForegroundColor Green
rtk init --show
