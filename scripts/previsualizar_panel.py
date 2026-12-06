"""Vista previa local sin .env, credenciales, BD ni conexiones a agentes.

Ejecutar con el entorno virtual del repositorio. Solo escucha en loopback.
No usar este script como servidor de despliegue.
"""
import os
import sys
from pathlib import Path
from unittest.mock import patch


def main():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    # No heredar URLs de agentes, rutas de secretos ni configuración de BD.
    os.environ.clear()
    os.environ["PIMS_ENV"] = "development"
    with patch("dotenv.load_dotenv", return_value=False):
        from app.main import app
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=9019, proxy_headers=False,
                access_log=False, log_level="warning")


if __name__ == "__main__":
    main()
