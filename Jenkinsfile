// Declarative pipeline for the Tally expense tracker.
// Stages: lint, build, containerized deployment, containerized Selenium tests, email.
// Required plugins: Git, Pipeline, Docker Pipeline, GitHub, Email Extension, JUnit.

pipeline {
    agent any

    options {
        disableConcurrentBuilds()
        buildDiscarder(logRotator(numToKeepStr: '10', artifactNumToKeepStr: '10'))
    }

    // Runs the pipeline whenever GitHub sends a push event to /github-webhook/.
    triggers {
        githubPush()
    }

    environment {
        APP_IMAGE        = 'tally-web'
        TEST_IMAGE       = 'tally-selenium-tests'
        NETWORK          = 'tally-net'
        DB_CONTAINER     = 'tally-db'
        APP_CONTAINER    = 'tally-app'
        DB_VOLUME        = 'tally-db-data'
        APP_PORT         = '5000'
        DB_NAME          = 'expense_db'
        DB_USER          = 'tally'
        DB_PASSWORD      = 'tally_pass'
        DB_ROOT_PASSWORD = 'tally_root_pass'
        NOTIFY_EMAIL     = 'sumrunfatima57@gmail.com'
    }

    stages {

        stage('Checkout') {
            steps {
                checkout scm
                sh 'mkdir -p reports && rm -f reports/report.xml reports/flake8.txt'
            }
        }

        // Stage 1 ---------------------------------------------------------
        stage('Code Linting') {
            steps {
                script {
                    docker.image('python:3.11-slim').inside('-e HOME=/tmp') {
                        sh '''
                            pip install --quiet --user flake8
                            echo "Pass 1: syntax errors and undefined names (fails the build)"
                            python -m flake8 app tests --select=E9,F63,F7,F82 --show-source --statistics

                            echo "Pass 2: full style report (written to reports/flake8.txt)"
                            python -m flake8 app tests --exit-zero --statistics --tee \
                                --output-file=reports/flake8.txt
                            echo "Style findings: $(grep -c ':[0-9]*:[0-9]*:' reports/flake8.txt || true)"
                        '''
                    }
                }
            }
            post {
                always {
                    archiveArtifacts artifacts: 'reports/flake8.txt', allowEmptyArchive: true
                }
            }
        }

        // Stage 2 ---------------------------------------------------------
        stage('Code Build') {
            steps {
                script {
                    docker.image('python:3.11-slim').inside('-e HOME=/tmp') {
                        sh '''
                            python -m venv /tmp/build-venv
                            /tmp/build-venv/bin/pip install --quiet -r requirements.txt
                            /tmp/build-venv/bin/python -m compileall -q app
                            /tmp/build-venv/bin/python -c "from app import create_app; print('Application imports cleanly')"
                        '''
                    }
                }
            }
        }

        // Stage 3 ---------------------------------------------------------
        stage('Containerized Deployment') {
            steps {
                sh '''
                    docker network inspect $NETWORK >/dev/null 2>&1 || docker network create $NETWORK
                    docker rm -f $APP_CONTAINER $DB_CONTAINER >/dev/null 2>&1 || true

                    echo "Building the application image"
                    docker build -t $APP_IMAGE:$BUILD_NUMBER -t $APP_IMAGE:latest .

                    echo "Starting the database container"
                    docker run -d --name $DB_CONTAINER --network $NETWORK \
                        -e MYSQL_ROOT_PASSWORD=$DB_ROOT_PASSWORD \
                        -e MYSQL_DATABASE=$DB_NAME \
                        -e MYSQL_USER=$DB_USER \
                        -e MYSQL_PASSWORD=$DB_PASSWORD \
                        -v $DB_VOLUME:/var/lib/mysql \
                        --health-cmd="mysqladmin ping -h 127.0.0.1 -uroot -p$DB_ROOT_PASSWORD" \
                        --health-interval=5s --health-timeout=5s --health-retries=24 \
                        mysql:8.0

                    status=""
                    for i in $(seq 1 40); do
                        status=$(docker inspect -f '{{.State.Health.Status}}' $DB_CONTAINER)
                        echo "Database health: $status"
                        if [ "$status" = "healthy" ]; then break; fi
                        sleep 3
                    done
                    if [ "$status" != "healthy" ]; then docker logs $DB_CONTAINER; exit 1; fi

                    echo "Starting the application container"
                    docker run -d --name $APP_CONTAINER --network $NETWORK \
                        -p $APP_PORT:5000 \
                        -e DB_HOST=$DB_CONTAINER \
                        -e DB_NAME=$DB_NAME \
                        -e DB_USER=$DB_USER \
                        -e DB_PASSWORD=$DB_PASSWORD \
                        -e SEED_DEMO=true \
                        $APP_IMAGE:latest

                    echo "Checking that the application answers on port $APP_PORT"
                    ok=""
                    for i in $(seq 1 30); do
                        if curl -fsS http://localhost:$APP_PORT/health; then ok=yes; break; fi
                        sleep 3
                    done
                    if [ "$ok" != "yes" ]; then docker logs $APP_CONTAINER; exit 1; fi
                '''
            }
        }

        // Stage 4 ---------------------------------------------------------
        stage('Containerized Selenium Testing') {
            steps {
                sh '''
                    docker build -t $TEST_IMAGE:$BUILD_NUMBER -t $TEST_IMAGE:latest -f tests/Dockerfile tests

                    docker run --rm --name tally-selenium --network $NETWORK --shm-size=1g \
                        --user "$(id -u):$(id -g)" -e HOME=/tmp \
                        -e BASE_URL=http://$APP_CONTAINER:5000 \
                        -v "$WORKSPACE/reports:/reports" \
                        $TEST_IMAGE:latest
                '''
            }
            post {
                always {
                    junit allowEmptyResults: true, testResults: 'reports/report.xml'
                    archiveArtifacts artifacts: 'reports/report.xml', allowEmptyArchive: true
                }
            }
        }
    }

    // Stage 5 -------------------------------------------------------------
    // Runs for every outcome, so the email and its attachment go out on success and failure.
    post {
        always {
            script {
                // If an earlier stage failed, no test run produced a report. Write a small
                // placeholder so the email still carries a report.xml attachment.
                if (!fileExists('reports/report.xml')) {
                    writeFile file: 'reports/report.xml', text: '<?xml version="1.0" encoding="UTF-8"?>\n' +
                        '<testsuites><testsuite name="selenium" tests="0" failures="0" errors="0" skipped="0">' +
                        '<system-out>Selenium tests did not run because an earlier stage failed.</system-out>' +
                        '</testsuite></testsuites>\n'
                }
                archiveArtifacts artifacts: 'reports/report.xml', allowEmptyArchive: true

                def result = currentBuild.currentResult
                def status = (result == 'SUCCESS') ? 'Success' : 'Failure'

                emailext(
                    to: env.NOTIFY_EMAIL,
                    subject: "Tally pipeline #${env.BUILD_NUMBER}: ${status}",
                    mimeType: 'text/plain',
                    attachmentsPattern: 'reports/report.xml',
                    body: """Build number: ${env.BUILD_NUMBER}
Pipeline status: ${status} (${result})
Build URL: ${env.BUILD_URL}

The Selenium test report (report.xml, JUnit XML) is attached.
"""
                )
            }
            sh 'docker image prune -f >/dev/null 2>&1 || true'
        }
    }
}
