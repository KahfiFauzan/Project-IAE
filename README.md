## Running the Project with Docker

This project is composed of several Python microservices, each with its own Dockerfile and exposed port. All services are orchestrated using Docker Compose. Below are the key details and instructions for running the project in a Dockerized environment.

### Project-Specific Docker Requirements
- **Python Versions:**
  - Most services use `python:3.11-slim` as the base image, except `bookingservice` and `paymentservice` which use `python:3.10-slim`.
- **Dependencies:**
  - Each service installs dependencies from its own `requirements.txt` inside a Python virtual environment (`venv`).
  - Build dependencies such as `build-essential` or `gcc` are installed as needed during the build stage.
- **Non-root Users:**
  - All services run as non-root users for improved security.

### Environment Variables
- Some services set environment variables such as `FLASK_APP`, `PYTHONUNBUFFERED`, and `FLASK_ENV` in their Dockerfiles.
- The `docker-compose.yml` includes commented `env_file` lines for each service. If you have environment variables to set, create a `.env` file in the respective service directory and uncomment the corresponding line in the compose file.

### Exposed Ports (per service)
| Service                | Container Port | Host Port |
|------------------------|---------------|-----------|
| bookingservice         | 5001          | 5001      |
| paymentservice         | 5002          | 5002      |
| ticketservice          | 5003          | 5003      |
| driverservice          | 5004          | 5004      |
| routeservice           | 5005          | 5005      |
| graphql_gateway        | 5000          | 5000      |
| vehicleservice         | 5008          | 5008      |

### Build and Run Instructions
1. **Ensure Docker and Docker Compose are installed.**
2. **Build and start all services:**
   ```sh
   docker compose up --build
   ```
   This will build all service images and start the containers as defined in `docker-compose.yml`.
3. **Accessing Services:**
   - Each service is available on its respective port on `localhost` (see table above).
   - The GraphQL Gateway is accessible at [http://localhost:5000](http://localhost:5000).

### Special Configuration Notes
- **Database Files:**
  - Each service includes a `databases/` directory with its own SQLite database file. These are copied into the container at build time.
- **Instance Directories:**
  - Some services have an `instance/` directory (empty by default). If you need to persist or mount instance-specific files, update the Dockerfile and compose file accordingly.
- **.env Files:**
  - If you need to set environment variables, create a `.env` file in the relevant service directory and uncomment the `env_file` line in the compose file for that service.
- **Network:**
  - All services are connected to a custom Docker network named `backend` for internal communication.

### Service Dependencies
- The `graphql_gateway` service depends on all other services and will start after they are up.

---

_Keep this section up to date if you modify the Docker setup or add new services._
