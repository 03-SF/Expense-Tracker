# Tally: expense tracker with a Jenkins CI/CD pipeline

Tally is a small web app for recording expenses, grouping them by category and
seeing monthly totals. It exists to be the application that the Jenkins pipeline
lints, builds, deploys in Docker and tests with Selenium.

## Technology

| Part | Choice |
| --- | --- |
| Web application | Python 3.11, Flask 3, Gunicorn |
| Database | MySQL 8.0 (PyMySQL driver), tables `categories` and `expenses` |
| Linting | flake8 |
| Browser tests | Selenium 4 with headless Chromium, run by pytest |
| Test report | JUnit XML (`reports/report.xml`) |
| Containers | Docker, one container per service on a shared network |
| Automation | Jenkins declarative pipeline on AWS EC2 |

## What the app does

* Add an expense with a title, amount, date, category and optional note.
* Month selector at the top of the page (or all time).
* Total for the month, plus a total and share for each of the seven categories.
* Click a category to filter the list, click it again to clear the filter.
* Delete an expense.
* `GET /health` returns `{"status": "ok"}` when the database is reachable.

## Project layout

```
expense-tracker/
  app/                     Flask application (routes, database helpers, templates, CSS, fonts)
  tests/                   Selenium tests, their Dockerfile and requirements
  Dockerfile               Image for the web application
  docker-compose.yml       Local stack (app + MySQL, optional Selenium run)
  Jenkinsfile              Declarative pipeline
  requirements.txt         Application dependencies
  .flake8                  Lint settings
  reports/                 Lint output and the Selenium report land here
```

## Run it locally with Docker Compose

```bash
docker compose up --build -d
# open http://localhost:5000

# run the Selenium tests against it
docker compose --profile test run --rm selenium
# the JUnit report is written to reports/report.xml

docker compose down        # add -v to also remove the database volume
```

Setting `SEED_DEMO=true` (already set in the compose file and the Jenkinsfile) fills an
empty database with sample expenses so the page is not blank in screenshots.

## Environment variables

| Variable | Default | Purpose |
| --- | --- | --- |
| `DB_HOST` | `localhost` | Database host (the container name inside Docker) |
| `DB_PORT` | `3306` | Database port |
| `DB_NAME` | `expense_db` | Database name |
| `DB_USER` | `tally` | Database user |
| `DB_PASSWORD` | `tally_pass` | Database password |
| `SECRET_KEY` | `change-me-in-production` | Flask session key (used for flash messages) |
| `CURRENCY` | `Rs` | Currency label shown before amounts |
| `SEED_DEMO` | `false` | Insert sample data when the table is empty |

## AWS EC2 and Jenkins setup

Use Ubuntu 22.04 or 24.04 on at least a `t3.small` (2 GB RAM). A `t3.medium` is more
comfortable because Jenkins, MySQL and Chromium run on the same machine.

1. **Security group.** Open inbound ports 22 (SSH), 8080 (Jenkins) and 5000 (the app).
2. **Install Docker.**
   ```bash
   sudo apt update
   sudo apt install -y docker.io curl
   sudo systemctl enable --now docker
   ```
3. **Install Jenkins** (installed directly on the instance, not in a container, so the
   pipeline can share its workspace with the containers it starts).
   ```bash
   sudo apt install -y fontconfig openjdk-17-jre
   sudo wget -O /usr/share/keyrings/jenkins-keyring.asc https://pkg.jenkins.io/debian-stable/jenkins.io-2023.key
   echo "deb [signed-by=/usr/share/keyrings/jenkins-keyring.asc] https://pkg.jenkins.io/debian-stable binary/" | sudo tee /etc/apt/sources.list.d/jenkins.list > /dev/null
   sudo apt update
   sudo apt install -y jenkins
   sudo usermod -aG docker jenkins
   sudo systemctl enable --now jenkins
   sudo systemctl restart jenkins        # picks up the docker group
   sudo cat /var/lib/jenkins/secrets/initialAdminPassword
   ```
4. Open `http://<EC2_PUBLIC_IP>:8080`, unlock Jenkins with the password above and install the
   suggested plugins.
5. **Extra plugins** (Manage Jenkins, Plugins, Available plugins): Docker Pipeline,
   Email Extension. Git, Pipeline, GitHub and JUnit come with the suggested set.

## Push the code to GitHub

```bash
cd expense-tracker
git init
git add .
git commit -m "Tally expense tracker with Jenkins pipeline"
git branch -M main
git remote add origin https://github.com/<your-user>/<your-repo>.git
git push -u origin main
```

## Create the Jenkins job

1. New Item, name it `tally-pipeline`, choose **Pipeline**.
2. Build Triggers: tick **GitHub hook trigger for GITScm polling**.
3. Pipeline: Definition **Pipeline script from SCM**, SCM **Git**, your repository URL,
   branch `*/main`, Script Path `Jenkinsfile`. Add credentials if the repository is private.
4. Save and click **Build Now** once. The first run registers the `githubPush()` trigger.

## GitHub webhook

Repository, Settings, Webhooks, Add webhook:

* Payload URL: `http://<EC2_PUBLIC_IP>:8080/github-webhook/` (keep the trailing slash)
* Content type: `application/json`
* Events: **Just the push event**

A green tick next to the delivery means Jenkins received it. Every `git push` now starts a build.

## Email notification

1. Manage Jenkins, System, **Jenkins Location**: set *System Admin e-mail address* to the
   address you will send from.
2. Same page, **Extended E-mail Notification**:
   * SMTP server `smtp.gmail.com`, SMTP port `465`, tick **Use SSL**
   * Add credentials: your Gmail address and a Gmail **app password**
     (Google Account, Security, 2-Step Verification, App passwords)
   * Default content type: Plain Text
3. Edit `NOTIFY_EMAIL` in the `Jenkinsfile` to the address that should receive reports.

The email contains the build number, the status (Success or Failure) and the build URL,
with `report.xml` attached. It is sent from the pipeline's `post { always { ... } }` block,
so it goes out for failed runs too. If a build fails before the tests run, a small
placeholder `report.xml` is attached so the attachment is always present.

## How the pipeline maps to the assignment

| Assignment stage | Jenkins stage | What happens |
| --- | --- | --- |
| Stage 1: Code Linting | `Code Linting` | Fetches the code, then runs flake8 in a `python:3.11-slim` container. Pass 1 fails the build on syntax errors and undefined names. Pass 2 writes every style finding to `reports/flake8.txt`, which is archived. |
| Stage 2: Code Build | `Code Build` | Installs `requirements.txt` into a virtual environment, byte-compiles the app and checks that it imports. A failure stops the pipeline. |
| Stage 3: Containerized Deployment | `Containerized Deployment` | Builds the app image, starts MySQL in its own container with a health check, starts the app container on the same Docker network (`tally-net`), publishes port 5000 and polls `/health`. |
| Stage 4: Containerized Selenium Testing | `Containerized Selenium Testing` | Builds `tests/Dockerfile`, runs six Selenium tests in a container against `http://tally-app:5000`, writes JUnit XML to `reports/report.xml`, publishes it with the `junit` step and archives it. |
| Stage 5: Email Notification | `post { always }` | Sends the email described above. |

### The six Selenium tests

1. Home page loads with the form and all seven category totals.
2. A new expense appears in the list with the right amount and category.
3. The category total and the month total rise by the amount added.
4. Clicking a category shows only that category's expenses.
5. Deleting an expense removes it.
6. Invalid input (empty form, zero amount) is rejected with clear messages.

Tests create rows whose titles start with `selenium-` and remove them afterwards, so the
deployed data is left as it was.

## Screenshots to include in the report

1. EC2 instance running, and the security group rules.
2. `jenkins --version` or the Jenkins dashboard, and the installed plugins list.
3. The GitHub repository and the webhook page showing a successful delivery.
4. The job configuration (trigger and Pipeline script from SCM).
5. A build triggered by a push (build cause reads "Started by GitHub push").
6. Stage View with all stages green, then Console Output for each stage.
7. Archived artifacts (`flake8.txt`, `report.xml`) and the Test Result page.
8. `docker ps` showing `tally-app` and `tally-db`, and the app open at `http://<EC2_PUBLIC_IP>:5000`.
9. The email received, with `report.xml` attached.
10. A deliberately failed build (for example add a syntax error) and the failure email.

## Troubleshooting

* **`permission denied` on the Docker socket.** The `jenkins` user is not in the `docker`
  group, or Jenkins was not restarted after adding it.
* **Webhook shows a timeout or 403.** Port 8080 is closed in the security group, or the URL is
  missing the trailing slash.
* **App cannot reach the database.** Both containers must be on `tally-net`, and the app must use
  the container name `tally-db` as `DB_HOST`. The app retries for about a minute while MySQL starts.
* **Email not sent.** Check the SMTP credentials, that the app password has no spaces, and the
  Jenkins System Log for `emailext` errors.
* **Selenium cannot start Chromium.** The test container needs `--shm-size=1g` (already set).
