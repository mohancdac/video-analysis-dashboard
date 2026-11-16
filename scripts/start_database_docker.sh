#!/usr/bin/env bash
# ==============================================================================
# C-DAC Video Analysis & Similarity Database - Docker Manager
# Usage:
#   ./scripts/start_database_docker.sh start     - Start Docker DB & restore data
#   ./scripts/start_database_docker.sh stop      - Stop Docker DB container
#   ./scripts/start_database_docker.sh logs      - Tail restore & runtime logs
#   ./scripts/start_database_docker.sh status    - Check container health & ports
#   ./scripts/start_database_docker.sh reset     - Wipe volume and rebuild clean
# ==============================================================================

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_DIR"

# Text formatting
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
BLUE='\033[0;34m'
CYAN='\033[0;36m'
NC='\033[0m' # No Color

# Determine docker compose command (v2 'docker compose' or v1 'docker-compose')
if docker compose version >/dev/null 2>&1; then
    DOCKER_CMD="docker compose"
elif command -v docker-compose >/dev/null 2>&1; then
    DOCKER_CMD="docker-compose"
else
    echo -e "${RED}[ERROR] Neither 'docker compose' nor 'docker-compose' is installed.${NC}"
    echo "Please install Docker from https://docs.docker.com/engine/install/"
    exit 1
fi

ACTION="${1:-start}"

case "$ACTION" in
    start)
        echo -e "${CYAN}=================================================================${NC}"
        echo -e "${CYAN}   Starting Video Analysis & Similarity PostgreSQL in Docker    ${NC}"
        echo -e "${CYAN}=================================================================${NC}"
        
        # Check if port 5432 is already bound by a native PostgreSQL instance
        if lsof -ti :5432 >/dev/null 2>&1 && ! docker ps --filter "name=video_analysis_postgres" --format "{{.Names}}" | grep -q video_analysis_postgres; then
            echo -e "${YELLOW}⚠️ Warning: Port 5432 is already in use by a native PostgreSQL instance on this machine.${NC}"
            echo -e "Starting Docker on port ${GREEN}5433${NC} instead..."
            export POSTGRES_PORT=5433
        else
            export POSTGRES_PORT=5432
        fi

        $DOCKER_CMD up -d db

        echo -e "\n${GREEN}✓ PostgreSQL Docker container is running!${NC}"
        local_ip=$(hostname -I 2>/dev/null | awk '{print $1}')
        echo -e "  • Container Name: ${BLUE}video_analysis_postgres${NC}"
        echo -e "  • Database Port:  ${GREEN}${POSTGRES_PORT}${NC}"
        echo -e "  • Local Host:     ${CYAN}localhost:${POSTGRES_PORT}${NC}"
        if [ -n "$local_ip" ]; then
            echo -e "  • Network Host:   ${CYAN}${local_ip}:${POSTGRES_PORT}${NC} (Accessible by any laptop on LAN)"
        fi
        echo -e "  • Databases:      ${BLUE}video_analysis_db${NC} (630 cases) & ${BLUE}similarity${NC} (297 sites)"
        echo -e "  • User / Pass:    ${BLUE}postgres / postgres${NC}"
        echo -e "\nTo inspect database restoration progress:"
        echo -e "  ${YELLOW}$0 logs${NC}\n"
        ;;

    stop)
        echo -e "${CYAN}Stopping PostgreSQL Docker container...${NC}"
        $DOCKER_CMD stop db
        echo -e "${GREEN}✓ PostgreSQL container stopped.${NC}"
        ;;

    logs)
        echo -e "${CYAN}Tailing PostgreSQL container logs (Ctrl+C to exit)...${NC}"
        $DOCKER_CMD logs -f db
        ;;

    status)
        echo -e "${CYAN}--- Docker Database Status ---${NC}"
        docker ps --filter "name=video_analysis_postgres"
        ;;

    reset)
        echo -e "${RED}⚠️ Wiping PostgreSQL Docker volume and rebuilding fresh from dumps...${NC}"
        $DOCKER_CMD down -v
        echo -e "${GREEN}✓ Volume wiped. Re-run '$0 start' to rebuild from clean dumps.${NC}"
        ;;

    *)
        echo "Usage: $0 {start|stop|logs|status|reset}"
        exit 1
        ;;
esac
