# Control Jurídico 360 — portal remoto
Código independiente del conector Windows V3. No contiene datos judiciales reales.

Render: Web Service, Python, branch main, plan Free, Build Command: `python -m py_compile app.py`, Start Command: `python app.py`, Health Check Path: `/health`.
Configurar CJ360_USER (admin), CJ360_PASSWORD (16+ caracteres), CJ360_SYNC_TOKEN (32+ caracteres, distinto del anterior). No guardar secretos en GitHub. Usar HTTPS únicamente.

Después de desplegar, descargar sincronizar.py al equipo Windows con CJ360 V3, ejecutar `py -3 sincronizar.py` e introducir URL HTTPS asignada y token. La lectura SQLite es de solo lectura y el envío excluye rutas, anotaciones, nombres de clientes y documentos originales. Los radicados y datos procesales enviados siguen siendo información privada. El usuario debe autorizar su tratamiento en Render.

La memoria del plan gratuito es volátil: tras suspensión/reinicio puede quedar sin datos; sincronizar de nuevo. No existe almacenamiento persistente en la nube. El PDF se obtiene mediante la impresión del navegador. La consulta judicial y la agenda permanecen en el conector local. No se expone el puerto local. La sincronización inicial es manual; no se ha configurado una tarea Windows remota.
