pipeline {
    agent any

    options {
        buildDiscarder(logRotator(numToKeepStr: '20'))
        timestamps()
        disableConcurrentBuilds()
        timeout(time: 10, unit: 'MINUTES')
    }

    environment {
        PYTHONUNBUFFERED = '1'
        HEALTH_BASE_URL  = 'http://host.docker.internal:8080'
        MIN_REPLICAS     = '2'
    }

    stages {
        stage('1. Checkout SCM') {
            steps {
                checkout scm
                sh 'echo "Building commit: $(git rev-parse --short HEAD) ($(git log -1 --pretty=%s))"'
            }
        }

        stage('2. Syntax & Integrity Test') {
            steps {
                sh '''
                    set -e
                    python3 -m py_compile backend/app.py backend/tests/test_app.py
                    python3 -m unittest discover -s backend/tests -v
                    docker compose config -q
                    echo "Syntax, unit tests, concurrency race test, and Compose config passed."
                '''
            }
        }

        stage('3. Build & Scale Deploy') {
            steps {
                sh '''
                    set -e
                    docker compose up -d --build --scale backend=${MIN_REPLICAS}
                    docker compose ps
                '''
            }
        }

        stage('4. Health Check Verification') {
            steps {
                sh '''
                    set -e
                    echo "Waiting for Nginx frontend and all ${MIN_REPLICAS} backend replicas..."

                    EXPECTED_IDS=$(docker compose ps -q backend | cut -c1-12 | sort -u)
                    EXPECTED_COUNT=$(echo "${EXPECTED_IDS}" | grep -c . || true)
                    echo "Expected backend container IDs (${EXPECTED_COUNT}):"
                    echo "${EXPECTED_IDS}"
                    if [ "${EXPECTED_COUNT}" -lt "${MIN_REPLICAS}" ]; then
                        echo "ERROR: Expected at least ${MIN_REPLICAS} running backend replicas, found ${EXPECTED_COUNT}."
                        exit 1
                    fi

                    # Check frontend UI via Nginx
                    for attempt in $(seq 1 15); do
                        if curl -fsS -o /dev/null "${HEALTH_BASE_URL}/"; then
                            echo "Frontend UI reachable on attempt ${attempt}."
                            break
                        fi
                        if [ "${attempt}" -eq 15 ]; then
                            echo "ERROR: Frontend UI unreachable after 15 attempts."
                            exit 1
                        fi
                        sleep 2
                    done

                    # Verify every active backend replica responds via X-Handled-By
                    SEEN_FILE=$(mktemp)
                    trap 'rm -f "${SEEN_FILE}"' EXIT
                    for attempt in $(seq 1 36); do
                        HDR=$(curl -fsS -D - -o /dev/null "${HEALTH_BASE_URL}/api/health?ci=${attempt}" 2>/dev/null || true)
                        CID=$(echo "${HDR}" | awk -F': ' 'tolower($1)=="x-handled-by"{print $2}' | tr -d '\r' | cut -c1-12)
                        if [ -n "${CID}" ]; then
                            echo "${CID}" >> "${SEEN_FILE}"
                            UNIQUE_COUNT=$(sort -u "${SEEN_FILE}" | grep -c . || true)
                            echo "Probe ${attempt}: X-Handled-By=${CID} (unique=${UNIQUE_COUNT}/${EXPECTED_COUNT})"
                            if [ "${UNIQUE_COUNT}" -ge "${EXPECTED_COUNT}" ]; then
                                echo "SUCCESS: All ${EXPECTED_COUNT} backend replicas verified healthy through Nginx Round Robin."
                                curl -fsS "${HEALTH_BASE_URL}/api/health"
                                echo ""
                                exit 0
                            fi
                        else
                            echo "Probe ${attempt}: waiting for backend readiness..."
                        fi
                        sleep 1
                    done

                    echo "ERROR: Not all replicas observed via X-Handled-By. Seen:"
                    sort -u "${SEEN_FILE}"
                    docker compose logs --tail=30 backend nginx || true
                    exit 1
                '''
            }
        }
    }

    post {
        success {
            echo 'CI/CD Pipeline SUCCESS — Aplikasi ter-deploy dengan >= 2 replika dan lolos verifikasi health check.'
        }
        failure {
            echo 'CI/CD Pipeline FAILED — Periksa Console Output pada stage yang gagal.'
        }
    }
}
