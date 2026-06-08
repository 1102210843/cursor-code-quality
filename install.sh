#!/bin/bash
# Code Quality MCP Server - Install Script (macOS/Linux)
# Usage:
#   ./install.sh              Auto-detect and configure all clients
#   ./install.sh cursor       Configure Cursor only
#   ./install.sh claude       Configure Claude Desktop only
#   ./install.sh claudecode   Configure Claude Code only
#   ./install.sh codex        Configure Codex only
#   ./install.sh opencode     Configure OpenCode only
#   ./install.sh trae         Configure Trae only
#   ./install.sh --update     Update core files + skills (skip MCP config)
#   ./install.sh --uninstall  Remove MCP config from all clients

set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
MCP_SCRIPT="$HOME/.code-quality/mcp_server.py"
PYTHON_CMD=""
for cmd in python3 python; do
    if command -v "$cmd" &>/dev/null; then
        PYTHON_CMD="$cmd"
        break
    fi
done

# Resolve to absolute path (avoids pyenv shim issues in GUI apps like Claude Desktop)
if [ -n "$PYTHON_CMD" ]; then
    RESOLVED=$("$PYTHON_CMD" -c "import sys; print(sys.executable)" 2>/dev/null)
    if [ -n "$RESOLVED" ] && [ -x "$RESOLVED" ]; then
        PYTHON_CMD="$RESOLVED"
    fi
fi

CLIENT="${1:-auto}"
UNINSTALL=0
UPDATE=0
if [ "$1" = "--uninstall" ] || [ "$2" = "--uninstall" ]; then
    UNINSTALL=1
    if [ "$1" = "--uninstall" ]; then CLIENT="auto"; fi
fi
if [ "$1" = "--update" ] || [ "$2" = "--update" ]; then
    UPDATE=1
    if [ "$1" = "--update" ]; then CLIENT="auto"; fi
fi

green()  { printf "\033[32m  OK: %s\033[0m\n" "$1"; }
yellow() { printf "\033[33m  WARN: %s\033[0m\n" "$1"; }
red()    { printf "\033[31m  FAIL: %s\033[0m\n" "$1"; }
info()   { printf "\033[90m  %s\033[0m\n" "$1"; }

# Ensure jq-like JSON manipulation via python
ensure_python() {
    if [ -z "$PYTHON_CMD" ]; then
        red "Python not found"
        exit 1
    fi
}

add_mcp_to_json() {
    local config_file="$1"
    local root_key="$2"  # mcpServers or mcp
    local server_name="$3"
    local extra_fields="${4:-}"  # optional extra fields like "type": "stdio"

    local dir
    dir=$(dirname "$config_file")
    mkdir -p "$dir"

    "$PYTHON_CMD" -c "
import json, os, sys

config_file = '$config_file'
root_key = '$root_key'
server_name = '$server_name'
python_cmd = '$PYTHON_CMD'
mcp_script = '$MCP_SCRIPT'
extra = '$extra_fields'

data = {}
if os.path.isfile(config_file):
    with open(config_file, 'r') as f:
        data = json.load(f)

if root_key not in data:
    data[root_key] = {}

if server_name in data[root_key]:
    print('EXISTS')
    sys.exit(0)

entry = {'command': python_cmd, 'args': [mcp_script]}
if extra == 'stdio':
    entry['type'] = 'stdio'

data[root_key][server_name] = entry

with open(config_file, 'w') as f:
    json.dump(data, f, indent=2)
print('ADDED')
" 2>/dev/null
}

remove_mcp_from_json() {
    local config_file="$1"
    local server_name="$2"

    [ ! -f "$config_file" ] && return

    "$PYTHON_CMD" -c "
import json, os
config_file = '$config_file'
server_name = '$server_name'
with open(config_file, 'r') as f:
    data = json.load(f)
changed = False
for key in ('mcpServers', 'mcp'):
    if key in data and server_name in data[key]:
        del data[key][server_name]
        changed = True
if changed:
    with open(config_file, 'w') as f:
        json.dump(data, f, indent=2)
    print('REMOVED')
" 2>/dev/null
}

# ---------------------------------------------------------------------------
# Client definitions
# ---------------------------------------------------------------------------

detect_cursor()    { [ -d "$HOME/.cursor" ]; }
detect_claude()    {
    [ -d "$HOME/Library/Application Support/Claude-3p" ] || [ -d "$HOME/Library/Application Support/Claude" ] || [ -d "$HOME/.config/Claude" ]
}
detect_claudecode(){ command -v claude &>/dev/null; }
detect_codex()     { command -v codex &>/dev/null; }
detect_opencode()  { command -v opencode &>/dev/null; }
detect_trae()      { [ -d "$HOME/.trae" ]; }

claude_config_path() {
    if [ -d "$HOME/Library/Application Support/Claude-3p" ]; then
        echo "$HOME/Library/Application Support/Claude-3p/claude_desktop_config.json"
    elif [ -d "$HOME/Library/Application Support/Claude" ]; then
        echo "$HOME/Library/Application Support/Claude/claude_desktop_config.json"
    else
        echo "$HOME/.config/Claude/claude_desktop_config.json"
    fi
}

# ---------------------------------------------------------------------------
# Pre-flight & Deploy
# ---------------------------------------------------------------------------

echo ""
if [ "$UPDATE" -eq 1 ]; then
    echo "============================================"
    echo "  Code Quality MCP - Update"
    echo "============================================"
else
    echo "============================================"
    echo "  Code Quality MCP - Install"
    echo "============================================"
fi
echo ""

ensure_python
green "Python: $PYTHON_CMD"

if [ "$UNINSTALL" -eq 0 ]; then
    # Skip dependency install on --update
    if [ "$UPDATE" -eq 0 ]; then
        # Resolve pip
        PIP_CMD=""
        for cmd in pip3 pip; do
            if command -v "$cmd" &>/dev/null; then PIP_CMD="$cmd"; break; fi
        done
        if [ -z "$PIP_CMD" ]; then red "pip not found"; exit 1; fi

        # Install Python dependencies
        for pkg in lizard mcp; do
            if "$PIP_CMD" show "$pkg" &>/dev/null; then
                green "$pkg already installed"
            else
                info "Installing $pkg ..."
                if "$PIP_CMD" install "$pkg" >/dev/null 2>&1; then
                    green "$pkg installed"
                else
                    red "$pkg install failed"; exit 1
                fi
            fi
        done

        # Optional: jscpd
        if command -v jscpd &>/dev/null; then
            green "jscpd available"
        elif command -v npm &>/dev/null; then
            info "Installing jscpd (optional) ..."
            npm install -g jscpd >/dev/null 2>&1 && green "jscpd installed" || yellow "jscpd install failed (optional)"
        else
            info "jscpd skipped (no Node.js)"
        fi
    fi

    # Deploy core files
    CODE_QUALITY_DIR="$HOME/.code-quality"
    mkdir -p "$CODE_QUALITY_DIR"
    cp "$SCRIPT_DIR/src/core.py" "$CODE_QUALITY_DIR/core.py"
    cp "$SCRIPT_DIR/src/mcp_server.py" "$CODE_QUALITY_DIR/mcp_server.py"
    cp "$SCRIPT_DIR/config/code-quality.json" "$CODE_QUALITY_DIR/code-quality.json"
    green "Core files deployed to $CODE_QUALITY_DIR"
fi

# ---------------------------------------------------------------------------
# Build target list
# ---------------------------------------------------------------------------

TARGETS=()
if [ "$CLIENT" = "auto" ]; then
    detect_cursor    && TARGETS+=("cursor")
    detect_claude    && TARGETS+=("claude")
    detect_claudecode && TARGETS+=("claudecode")
    detect_codex     && TARGETS+=("codex")
    detect_opencode  && TARGETS+=("opencode")
    detect_trae      && TARGETS+=("trae")

    if [ ${#TARGETS[@]} -eq 0 ]; then
        yellow "No supported AI clients detected."
        echo "Available: cursor, claude, claudecode, codex, opencode, trae"
        echo "Use: ./install.sh <client>"
        exit 0
    fi
    info "Detected clients: ${TARGETS[*]}"
else
    case "$CLIENT" in
        cursor|claude|claudecode|codex|opencode|trae) TARGETS+=("$CLIENT") ;;
        --uninstall) ;;
        *)
            red "Unknown client: $CLIENT"
            echo "Available: cursor, claude, claudecode, codex, opencode, trae"
            exit 1
            ;;
    esac
fi

echo ""

# ---------------------------------------------------------------------------
# Configure each client
# ---------------------------------------------------------------------------

SRC_SKILL="$SCRIPT_DIR/config/skills/code-quality/SKILL.md"

# Skill directory for each client (SKILL.md is universal format)
claude_desktop_skill_dir() {
    # Claude Desktop requires UI upload; generate zip instead
    echo ""
}

skill_dir_for() {
    case "$1" in
        cursor)     echo "$HOME/.cursor/skills/code-quality" ;;
        claude)     claude_desktop_skill_dir ;;
        claudecode) echo "$HOME/.claude/skills/code-quality" ;;
        codex)      echo "$HOME/.codex/skills/code-quality" ;;
        opencode)   echo "$HOME/.config/opencode/skills/code-quality" ;;
        trae)       echo "$HOME/.trae/skills/code-quality" ;;
    esac
}

deploy_skill() {
    local dir
    dir=$(skill_dir_for "$1")

    # Claude Desktop requires upload via UI
    if [ "$1" = "claude" ]; then
        local zip_path="$HOME/Desktop/code-quality-skill.zip"
        (cd "$SCRIPT_DIR/config/skills" && zip -qr "$zip_path" code-quality/)
        green "Skill zip created: ~/Desktop/code-quality-skill.zip"
        info "Claude Desktop requires manual upload:"
        info "  Settings > Customize > Skills > Upload Skill"
        info "  Select file on Desktop: code-quality-skill.zip"
        return
    fi

    if [ -n "$dir" ] && [ -f "$SRC_SKILL" ]; then
        mkdir -p "$dir"
        cp "$SRC_SKILL" "$dir/SKILL.md"
        green "Deployed skill: /code-quality"
    fi
}

remove_skill() {
    local dir
    dir=$(skill_dir_for "$1")
    if [ "$1" = "claude" ]; then
        local zip_path="$HOME/Desktop/code-quality-skill.zip"
        [ -f "$zip_path" ] && rm -f "$zip_path"
        info "Claude Desktop: remove skill via Settings > Customize > Skills"
        return
    fi
    if [ -n "$dir" ] && [ -d "$dir" ]; then
        rm -rf "$dir"
        green "Removed skill: /code-quality"
    fi
}

for client in "${TARGETS[@]}"; do
    printf "\033[36m--- %s ---\033[0m\n" "$client"

    if [ "$UNINSTALL" -eq 1 ]; then
        case "$client" in
            cursor)
                remove_mcp_from_json "$HOME/.cursor/mcp.json" "code-quality"
                ;;
            claude)
                remove_mcp_from_json "$(claude_config_path)" "code-quality"
                ;;
            claudecode)
                claude mcp remove code-quality 2>/dev/null && green "Removed from Claude Code" || yellow "Could not remove from Claude Code"
                ;;
            codex)
                if [ -f "$HOME/.codex/config.toml" ]; then
                    "$PYTHON_CMD" -c "
import re
f = '$HOME/.codex/config.toml'
with open(f, 'r') as fp:
    content = fp.read()
content = re.sub(r'\n?\[mcp_servers\.code-quality\][^\[]*', '', content)
with open(f, 'w') as fp:
    fp.write(content)
print('REMOVED')
" 2>/dev/null && green "Removed from Codex"
                fi
                ;;
            opencode)
                remove_mcp_from_json "$HOME/.config/opencode/config.json" "code-quality"
                ;;
            trae)
                remove_mcp_from_json "$HOME/.trae/mcp.json" "code-quality"
                ;;
        esac
        remove_skill "$client"
    else
        case "$client" in
            cursor)
                result=$(add_mcp_to_json "$HOME/.cursor/mcp.json" "mcpServers" "code-quality")
                [ "$result" = "EXISTS" ] && yellow "Already configured" || green "Configured Cursor MCP"
                ;;
            claude)
                config_path=$(claude_config_path)
                result=$(add_mcp_to_json "$config_path" "mcpServers" "code-quality")
                [ "$result" = "EXISTS" ] && yellow "Already configured" || green "Configured Claude Desktop"
                ;;
            claudecode)
                if claude mcp list 2>/dev/null | grep -q "code-quality"; then
                    yellow "Already configured"
                elif claude mcp add code-quality -- "$PYTHON_CMD" "$MCP_SCRIPT" 2>/dev/null; then
                    green "Configured Claude Code"
                else
                    red "Failed. Manual: claude mcp add code-quality -- $PYTHON_CMD $MCP_SCRIPT"
                fi
                ;;
            codex)
                if [ -f "$HOME/.codex/config.toml" ] && grep -q "mcp_servers.code-quality" "$HOME/.codex/config.toml" 2>/dev/null; then
                    yellow "Already configured"
                else
                    printf '\n[mcp_servers.code-quality]\ncommand = "%s"\nargs = ["%s"]\n' "$PYTHON_CMD" "$MCP_SCRIPT" >> "$HOME/.codex/config.toml"
                    green "Configured Codex"
                fi
                ;;
            opencode)
                result=$(add_mcp_to_json "$HOME/.config/opencode/config.json" "mcp" "code-quality" "stdio")
                [ "$result" = "EXISTS" ] && yellow "Already configured" || green "Configured OpenCode"
                ;;
            trae)
                result=$(add_mcp_to_json "$HOME/.trae/mcp.json" "mcpServers" "code-quality")
                [ "$result" = "EXISTS" ] && yellow "Already configured" || green "Configured Trae"
                ;;
        esac
        deploy_skill "$client"
    fi
done

echo ""
if [ "$UNINSTALL" -eq 0 ]; then
    printf "\033[32m============================================\033[0m\n"
    printf "\033[32m  Install complete!\033[0m\n"
    printf "\033[32m============================================\033[0m\n"
    echo ""
    echo "Restart your AI client to activate."
    echo "MCP Server: $MCP_SCRIPT"
    echo ""
else
    # Remove core files
    CODE_QUALITY_DIR="$HOME/.code-quality"
    if [ -d "$CODE_QUALITY_DIR" ]; then
        rm -rf "$CODE_QUALITY_DIR"
        green "Removed $CODE_QUALITY_DIR"
    fi
    printf "\033[32mUninstall complete.\033[0m\n"
fi
