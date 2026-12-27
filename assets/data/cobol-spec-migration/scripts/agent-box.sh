#!/bin/bash
# Run the coding agent (Antigravity CLI) in a fresh home inside two fences.
#   outer: bubblewrap. Only system folders, the JDK, one run folder and the sign-in token exist.
#   inner: the agent's own terminal sandbox: shell commands get no network and cannot see the token.
# The outer fence is required: in auto mode this agent may read files outside its work folder.
# usage: agent-box.sh RUN_DIR [agy arguments...]     env: JDK_DIR (Java 21), AGY_BIN, AGY_TOKEN
set -euo pipefail
run=$(realpath "$1"); shift
: "${JDK_DIR:?folder of a Java 21 JDK}"
AGY_BIN=$(realpath "${AGY_BIN:-$(command -v agy)}")
AGY_TOKEN=${AGY_TOKEN:-$HOME/.gemini/antigravity-cli/antigravity-oauth-token}
mkdir -p "$run/ws" "$run/home/.gemini/antigravity-cli"
cat >"$run/home/.gemini/antigravity-cli/settings.json" <<J
{"agentMode": "auto", "allowNonWorkspaceAccess": false, "enableTerminalSandbox": true,
 "toolPermission": "proceed-in-sandbox", "useG1Credits": false, "trustedWorkspaces": ["/work"],
 "permissions": {"allow": ["read_file(/jdk)"],
  "deny": ["read_url(*)", "execute_url(*)", "mcp(*)", "read_file(/home/agent/.gemini/antigravity-cli/antigravity-oauth-token)"]}}
J
touch "$run/home/.gemini/antigravity-cli/antigravity-oauth-token"
echo "agent:x:$(id -u):$(id -g)::/home/agent:/bin/bash" >"$run/passwd"
exec bwrap --unshare-all --share-net --die-with-parent --clearenv \
  --ro-bind /usr /usr --symlink usr/bin /bin --symlink usr/sbin /sbin --symlink usr/lib /lib --symlink usr/lib64 /lib64 \
  --ro-bind /etc/resolv.conf /etc/resolv.conf --ro-bind /etc/ssl /etc/ssl --ro-bind /etc/pki /etc/pki \
  --ro-bind "$run/passwd" /etc/passwd --ro-bind /etc/nsswitch.conf /etc/nsswitch.conf --ro-bind /etc/ld.so.cache /etc/ld.so.cache \
  --proc /proc --dev /dev --tmpfs /tmp --tmpfs /run \
  --ro-bind "$JDK_DIR" /jdk --ro-bind "$AGY_BIN" /opt/agy \
  --bind "$run/home" /home/agent \
  --ro-bind "$AGY_TOKEN" /home/agent/.gemini/antigravity-cli/antigravity-oauth-token \
  --bind "$run/ws" /work --chdir /work \
  --setenv HOME /home/agent --setenv PATH /jdk/bin:/usr/bin:/bin --setenv JAVA_HOME /jdk --setenv LANG C.UTF-8 \
  /opt/agy --no-server --sandbox --mode auto "$@"
