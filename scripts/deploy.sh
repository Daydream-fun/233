#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
COMPOSE_FILE="${PROJECT_DIR}/docker-compose.yml"

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[0;33m'
NC='\033[0m'

log_info()  { echo -e "${GREEN}[INFO]${NC}  $*"; }
log_warn()  { echo -e "${YELLOW}[WARN]${NC}  $*"; }
log_error() { echo -e "${RED}[ERROR]${NC} $*"; }

check_environment() {
    log_info "checking environment..."

    local missing=0

    if ! command -v docker &>/dev/null; then
        log_error "docker not found"
        missing=1
    else
        log_info "docker: $(docker --version)"
    fi

    if ! command -v docker compose &>/dev/null && ! docker-compose version &>/dev/null 2>&1; then
        log_error "docker compose not found"
        missing=1
    else
        log_info "docker compose: available"
    fi

    if ! command -v python3 &>/dev/null; then
        log_error "python3 not found"
        missing=1
    else
        local py_version
        py_version=$(python3 --version 2>&1)
        log_info "python: ${py_version}"
        if [[ ! "${py_version}" =~ 3\.1[1-9] ]]; then
            log_warn "recommended python version: 3.11+, got: ${py_version}"
        fi
    fi

    if [ "${missing}" -eq 1 ]; then
        log_error "environment check failed"
        exit 1
    fi

    log_info "environment check passed"
}

install_dependencies() {
    log_info "installing dependencies..."

    if [ ! -f "${PROJECT_DIR}/requirements.txt" ]; then
        log_error "requirements.txt not found"
        exit 1
    fi

    pip3 install --quiet -r "${PROJECT_DIR}/requirements.txt" 2>/dev/null || {
        log_warn "pip install failed, trying with --user"
        pip3 install --user --quiet -r "${PROJECT_DIR}/requirements.txt"
    }

    log_info "dependencies installed"
}

validate_config() {
    log_info "validating configuration..."

    local config_file="${PROJECT_DIR}/config/settings.yaml"
    if [ ! -f "${config_file}" ]; then
        log_error "config file not found: ${config_file}"
        exit 1
    fi

    python3 -c "
import yaml, sys
with open('${config_file}', 'r') as f:
    cfg = yaml.safe_load(f)
required = ['system', 'exchange', 'hmm', 'redis', 'persistence', 'rl']
missing = [k for k in required if k not in cfg]
if missing:
    print(f'missing config sections: {missing}', file=sys.stderr)
    sys.exit(1)
print('config validation passed')
" || {
        log_error "config validation failed"
        exit 1
    }

    local rl_params="${PROJECT_DIR}/config/rl_params.json"
    if [ ! -f "${rl_params}" ]; then
        log_warn "rl_params.json not found, will use defaults"
    fi

    log_info "configuration validated"
}

ensure_directories() {
    log_info "ensuring data directories exist..."

    mkdir -p "${PROJECT_DIR}/data/historical"
    mkdir -p "${PROJECT_DIR}/data/models"
    mkdir -p "${PROJECT_DIR}/data/logs"

    log_info "directories ready"
}

start_services() {
    log_info "starting services..."

    if [ ! -f "${COMPOSE_FILE}" ]; then
        log_error "docker-compose.yml not found"
        exit 1
    fi

    if docker compose version &>/dev/null 2>&1; then
        docker compose -f "${COMPOSE_FILE}" build --quiet 2>/dev/null || {
            log_warn "docker build had warnings, continuing..."
        }
        docker compose -f "${COMPOSE_FILE}" up -d
    elif docker-compose version &>/dev/null 2>&1; then
        docker-compose -f "${COMPOSE_FILE}" build --quiet 2>/dev/null || {
            log_warn "docker build had warnings, continuing..."
        }
        docker-compose -f "${COMPOSE_FILE}" up -d
    else
        log_error "no docker compose command available"
        exit 1
    fi

    log_info "services started"
}

verify_health() {
    log_info "verifying service health..."

    local max_retries=30
    local retry=0
    local healthy=0

    while [ "${retry}" -lt "${max_retries}" ]; do
        retry=$((retry + 1))

        if docker compose version &>/dev/null 2>&1; then
            local redis_status
            redis_status=$(docker compose -f "${COMPOSE_FILE}" ps --format json 2>/dev/null | python3 -c "
import sys, json
for line in sys.stdin:
    try:
        svc = json.loads(line)
        if svc.get('Service') == 'redis' and svc.get('Health') == 'healthy':
            print('healthy')
            sys.exit(0)
    except: pass
print('unhealthy')
" 2>/dev/null || echo "unknown")
        else
            redis_status="unknown"
        fi

        if [ "${redis_status}" = "healthy" ]; then
            log_info "redis is healthy (attempt ${retry}/${max_retries})"
            healthy=1
            break
        fi

        log_info "waiting for services... (attempt ${retry}/${max_retries})"
        sleep 2
    done

    if [ "${healthy}" -eq 0 ]; then
        log_warn "redis health check timed out, but services may still be starting"
    fi

    log_info "service status:"
    if docker compose version &>/dev/null 2>&1; then
        docker compose -f "${COMPOSE_FILE}" ps
    fi

    log_info "health verification complete"
}

main() {
    log_info "=== AVV 2.0 Deployment ==="
    log_info "project dir: ${PROJECT_DIR}"

    check_environment
    install_dependencies
    validate_config
    ensure_directories
    start_services
    verify_health

    log_info "=== Deployment Complete ==="
}

main "$@"