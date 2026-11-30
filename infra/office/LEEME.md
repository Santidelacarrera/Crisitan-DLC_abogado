# ORBIT LEGAL en el PC de la oficina (Windows 11 + Tailscale)

La app corre en el PC de la oficina y se usa desde el telefono, la tablet o el notebook, desde cualquier lugar, a traves de
Tailscale: una red privada y gratuita entre tus dispositivos. La app **no queda publicada en internet**; solo la ven los
dispositivos con Tailscale y tu cuenta.

Requisitos del PC: Windows 11, 16 GB de RAM, unos 40 GB libres de disco y quedar **encendido siempre** con la sesion de Windows
iniciada (se puede bloquear la pantalla con Windows + L; la app sigue funcionando).

## 1. Instalar Docker Desktop

1. Descargar desde https://www.docker.com/products/docker-desktop/ e instalar con las opciones por defecto (usa WSL 2).
   Es gratis para uso personal y para empresas pequenas (menos de 250 personas y menos de US$10 millones al ano).
2. Reiniciar si lo pide, abrir Docker Desktop y aceptar los terminos.
3. En Settings > General, dejar marcado **Start Docker Desktop when you sign in to your computer**.

## 2. Instalar Tailscale en el PC

1. Descargar desde https://tailscale.com/download/windows e instalar.
2. Iniciar sesion (con Google, Microsoft o Apple). Esa misma cuenta se usara en el telefono.
3. En https://login.tailscale.com/admin/machines, en el PC: menu `...` > **Disable key expiry**, para que no pida volver a
   iniciar sesion cada 6 meses.

## 3. Instalar ORBIT LEGAL

1. Descomprimir `orbit-legal.zip` en `C:\OrbitLegal` (una ruta sin espacios ni acentos).
2. Abrir `C:\OrbitLegal\infra\office` y hacer doble clic en **instalar.cmd**.
3. La primera vez tarda 10 a 20 minutos. Si Tailscale muestra un enlace para activar HTTPS, abrirlo, activarlo y volver a
   hacer doble clic en `instalar.cmd`.
4. Al final pide los datos del primer usuario (el abogado): nombre del estudio, nombre, correo y una contrasena de 12
   caracteres o mas.
5. Muestra la direccion de la app, del tipo `https://nombre-del-pc.algo.ts.net`.

**Muy importante:** copiar `infra\office\.env.office` y `infra\office\respaldo.env` a un pendrive guardado en un lugar seguro.
Ahi estan las claves que cifran los documentos y los respaldos: si el PC se pierde y no estan esas claves, no se puede recuperar nada.

## 4. Usarla desde el telefono

1. Instalar la app **Tailscale** (App Store o Google Play) e iniciar sesion con la misma cuenta.
2. Dejar Tailscale activado y abrir en el navegador la direccion del paso 3.
3. Entrar con el correo y la contrasena; la primera vez la app pide configurar la verificacion en dos pasos (con Google
   Authenticator, Microsoft Authenticator o similar). Guardar los codigos de respaldo que muestra.

Otros usuarios (por ejemplo la secretaria) se crean desde la pantalla **Usuarios** de la app. Para entrar desde su propio
dispositivo necesitan Tailscale: se invitan desde https://login.tailscale.com/admin/users (el plan gratis permite 3 usuarios),
o se comparte solo este PC con ellos desde el menu `...` > Share.

## Respaldos

- Se hacen solos todos los dias a las 13:00 en `Documentos\ORBIT respaldos` (cifrados; se guardan 30 dias). El resultado queda
  en `respaldo.log` dentro de esa carpeta.
- Para tener copia fuera del PC: instalar Google Drive para escritorio y mover esa carpeta dentro de Google Drive, o copiarla
  cada cierto tiempo a un disco externo. Si se cambia la carpeta, editar la tarea "ORBIT LEGAL respaldo" en el Programador de
  tareas y agregar `-Destino "ruta nueva"` al final de los argumentos.
- Para comprobar que un respaldo se puede restaurar (no toca los datos reales), en PowerShell:
  `C:\OrbitLegal\infra\office\respaldo.ps1 -Verificar "C:\ruta\db-<fecha>.dump.gpg"`

## Si algo falla

- **No abre desde el telefono:** revisar que el PC este encendido, con Docker Desktop abierto, y que Tailscale este activo en
  ambos dispositivos.
- **Despues de un corte de luz:** encender el PC e iniciar sesion en Windows; Docker Desktop y la app arrancan solos.
- **Actualizar a una version nueva:** reemplazar los archivos (sin borrar `.env.office` ni `respaldo.env`) y volver a hacer
  doble clic en `instalar.cmd`. Conserva los datos.
