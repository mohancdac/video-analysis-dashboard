#!/usr/bin/env bash
# ==============================================================================
# Video Analysis & Forensic Framework - Service & Port Manager
# Usage:
#   ./dev.sh start        - Start both Backend and Next.js Frontend
#   ./dev.sh stop         - Stop all running services and free ports
#   ./dev.sh restart      - Restart all services cleanly
#   ./dev.sh status       - Check active services, ports, and database tasks
#   ./dev.sh clean-ports  - Force free ports 8000, 3000, 8501
#   ./dev.sh logs         - Tail server logs
# ==============================================================================

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PID_DIR="$PROJECT_DIR/.pids"
LOG_DIR="$PROJECT_DIR/.logs"

mkdir -p "$PID_DIR" "$LOG_DIR"

PORTS=(8000 3000 8501)

# Text formatting
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
BLUE='\033[0;34m'
CYAN='\033[0;36m'
NC='\033[0m' # No Color

function free_port() {
    local port=$1
    local pids=$(lsof -ti :$port 2>/dev/null)
    if [ -n "$pids" ]; then
        echo -e "${YELLOW}Freeing port $port (Killing PIDs: $pids)...${NC}"
        kill -9 $pids 2>/dev/null || fuser -k ${port}/tcp 2>/dev/null
        sleep 0.5
    fi
}

function clean_all_ports() {
    echo -e "${CYAN}--- Cleaning all project ports (8000, 3000, 8501) ---${NC}"
    for port in "${PORTS[@]}"; do
        free_port $port
    done
    echo -e "${GREEN}All project ports are now free!${NC}"
}

function check_service_status() {
    echo -e "${CYAN}=================================================================${NC}"
    echo -e "${CYAN}          VIDEO ANALYSIS FRAMEWORK - STATUS MONITOR             ${NC}"
    echo -e "${CYAN}=================================================================${NC}"
    
    # 1. Ports & Services
    echo -e "\n${BLUE}▶ Active Network Ports:${NC}"
    for port in "${PORTS[@]}"; do
        local pids=$(lsof -ti :$port 2>/dev/null)
        if [ -n "$pids" ]; then
            local cmd=$(ps -p $pids -o comm= 2>/dev/null | head -n1)
            echo -e "  - Port ${GREEN}$port${NC}: [RUNNING] (PID: $pids, Process: $cmd)"
        else
            echo -e "  - Port ${YELLOW}$port${NC}: [FREE / IDLE]"
        fi
    done

    # 2. Database Tasks
    if [ -f "$PROJECT_DIR/venv/bin/python" ]; then
        echo -e "\n${BLUE}▶ Active & Recent Database Tasks:${NC}"
        "$PROJECT_DIR/venv/bin/python" -c "
from database import SessionLocal
from models import VideoTask
try:
    db = SessionLocal()
    running = db.query(VideoTask).filter(VideoTask.status.in_(['processing', 'pending', 'waiting_for_otp'])).all()
    if running:
        print(f'  ⚠️ Found {len(running)} ongoing / pending tasks:')
        for t in running:
            print(f'     • Task #{t.id} | Status: {t.status} | Progress: {int(t.progress * 100)}% | Target: {t.original_filename}')
    else:
        print('  ✅ No hanging or ongoing tasks. System is clean.')
    db.close()
except Exception as e:
    print(f'  (Could not fetch DB tasks: {e})')
"
    fi
    echo -e "${CYAN}=================================================================${NC}"
}

function start_services() {
    echo -e "${CYAN}--- Starting Video Analysis Framework Services ---${NC}"
    
    # Activate virtual environment if available
    if [ -f "$PROJECT_DIR/venv/bin/activate" ]; then
        source "$PROJECT_DIR/venv/bin/activate"
    fi

    # Free ports first
    clean_all_ports

    # 1. Start FastAPI Backend
    python -m uvicorn api:app --host 0.0.0.0 --port 8000 --reload \
        --reload-exclude "outputs/*" \
        --reload-exclude "uploads/*" \
        --reload-exclude "temp_videos/*" \
        --reload-exclude ".logs/*" > "$LOG_DIR/backend.log" 2>&1 &
    local backend_pid=$!
    echo $backend_pid > "$PID_DIR/backend.pid"
    echo -e "${GREEN}✓ FastAPI Backend started (PID: $backend_pid). Logs: .logs/backend.log${NC}"

    # 2. Start Next.js Frontend
    echo -e "\n${BLUE}[2/2] Launching Next.js Frontend on port 3000...${NC}"
    (cd "$PROJECT_DIR/frontend" && npm run dev > "$LOG_DIR/frontend.log" 2>&1) &
    local frontend_pid=$!
    echo $frontend_pid > "$PID_DIR/frontend.pid"
    echo -e "${GREEN}✓ Next.js Frontend started (PID: $frontend_pid). Logs: .logs/frontend.log${NC}"

    sleep 2
    local ip=$(hostname -I 2>/dev/null | awk '{print $1}')
    echo -e "\n${GREEN}=================================================================${NC}"
    echo -e "${GREEN}  🎉 All services launched successfully!${NC}"
    echo -e "  • Frontend (Local):   ${CYAN}http://localhost:3000${NC}"
    if [ -n "$ip" ]; then
        echo -e "  • Frontend (Network): ${CYAN}http://$ip:3000${NC}"
    fi
    echo -e "  • Backend API:        ${CYAN}http://localhost:8000${NC}"
    echo -e "  • API Docs (Swagger): ${CYAN}http://localhost:8000/docs${NC}"
    echo -e "${GREEN}=================================================================${NC}"
    echo -e "Run ${YELLOW}./dev.sh status${NC} to check status, or ${YELLOW}./dev.sh stop${NC} to shut down.\n"
}

function stop_services() {
    echo -e "${CYAN}--- Stopping all services ---${NC}"
    
    # Kill stored PIDs
    for pidfile in "$PID_DIR"/*.pid; do
        if [ -f "$pidfile" ]; then
            local pid=$(cat "$pidfile")
            if [ -n "$pid" ] && ps -p $pid > /dev/null 2>&1; then
                kill -15 $pid 2>/dev/null || kill -9 $pid 2>/dev/null
            fi
            rm -f "$pidfile"
        fi
    done

    # Clean ports
    clean_all_ports
    echo -e "${GREEN}✓ All services stopped and ports freed.${NC}"
}

function show_logs() {
    local target=$1
    if [ "$target" == "backend" ]; then
        tail -f "$LOG_DIR/backend.log"
    elif [ "$target" == "frontend" ]; then
        tail -f "$LOG_DIR/frontend.log"
    else
        tail -f "$LOG_DIR"/*.log
    fi
}

case "$1" in
    start)
        start_services
        ;;
    stop)
        stop_services
        ;;
    restart)
        stop_services
        sleep 1
        start_services
        ;;
    status)
        check_service_status
        ;;
    clean-ports)
        clean_all_ports
        ;;
    logs)
        show_logs "$2"
        ;;
    *)
        echo -e "Usage: $0 {start|stop|restart|status|clean-ports|logs [backend|frontend]}"
        exit 1
        ;;
esac
