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
3. La primera vez tarda 15 a 30 minutos (descarga tambien el modelo de busqueda, ~1 GB). Si Tailscale muestra un enlace para activar HTTPS, abrirlo, activarlo y volver a
   hacer doble clic en `instalar.cmd`.
4. Pregunta si se activa la **IA externa** (ver abajo). Si se responde que si, pide dos claves (Enter vacio omite una):
   - **Gemini** (principal): crearla en https://aistudio.google.com/apikey con la cuenta que tiene los creditos.
   - **Groq** (respaldo gratis): crearla en https://console.groq.com/keys (no pide tarjeta).
5. Al final pide los datos del primer usuario (el abogado): nombre del estudio, nombre, correo y una contrasena de 12
   caracteres o mas.
6. Muestra la direccion de la app, del tipo `https://nombre-del-pc.algo.ts.net`.

**Muy importante:** copiar `infra\office\.env.office` y `infra\office\respaldo.env` a un pendrive guardado en un lugar seguro.
Ahi estan las claves que cifran los documentos y los respaldos: si el PC se pierde y no estan esas claves, no se puede recuperar nada.

**Cifrado del disco:** los documentos van cifrados por la app, pero la base de datos (clientes, causas, notas) queda en el disco
de Docker sin cifrar. Antes de instalar, activar **Cifrado de dispositivo** (Configuracion > Privacidad y seguridad) o
**BitLocker** (Windows Pro) y guardar la clave de recuperacion fuera del PC. Si el disco no esta cifrado, el instalador avisa y
pregunta si continuar.

## 4. Usarla desde el telefono

1. Instalar la app **Tailscale** (App Store o Google Play) e iniciar sesion con la misma cuenta.
2. Dejar Tailscale activado y abrir en el navegador la direccion del paso 3.
3. Entrar con el correo y la contrasena; la primera vez la app pide configurar la verificacion en dos pasos (con Google
   Authenticator, Microsoft Authenticator o similar). Guardar los codigos de respaldo que muestra.

Otros usuarios (por ejemplo la secretaria) se crean desde la pantalla **Usuarios** de la app. Para entrar desde su propio
dispositivo necesitan Tailscale: se invitan desde https://login.tailscale.com/admin/users (el plan gratis permite 3 usuarios),
o se comparte solo este PC con ellos desde el menu `...` > Share.

## Inteligencia artificial

- **Busqueda por significado (siempre activa):** encuentra documentos aunque no se usen las mismas palabras ("despido" encuentra
  "termino de la relacion laboral"). Corre en este PC; ningun texto sale.
- **Asistente sin IA externa (siempre activo):** entiende preguntas escritas de cualquier forma ("como va lo de Perez",
  "cuanta plata dice el contrato de arriendo", "tengo algo manana") y muestra el resumen de la causa, sus documentos, el texto
  de un documento, sus montos y fechas, la cronologia, la agenda o las tareas. Si hay varias causas posibles, pregunta cual.
  No redacta, no opina ni analiza.
- **IA externa (opcional):** el asistente razona como un abogado de apoyo: decide que causas y documentos revisar, los lee
  completos, calcula con calculadora, compara versiones, separa hechos (con documento y pagina) de su analisis y dice lo que no
  esta en los documentos. La lectura de documentos detecta mas datos, que siempre quedan como sugeridos hasta confirmarlos.
  - Usa **Gemini** (`gemini-4-hydrogen`, se paga con los creditos de la cuenta de Google) y, si falla o se agotan los
    creditos, **Groq** (gratis con limite diario). Si ambos fallan, sigue el asistente sin IA externa.
  - Costo aproximado con Gemini: US$0,02 a 0,15 por pregunta segun cuanto lea (estimado, no medido). El gasto se ve en Google
    AI Studio; en Google Cloud Billing se puede crear una alerta de presupuesto. Para mas capacidad de analisis se puede cambiar `LLM_MODEL=gemini-4-neon` (el doble
    de caro) en `.env.office` y volver a ejecutar `instalar.cmd`.
  - Lo que se envia: la pregunta y el texto de las causas y documentos que el asistente consulta, y el texto de cada documento
    nuevo al leerlo. RUT, correos y celulares se reemplazan por marcadores antes de enviarlos; los nombres de personas no.
    Google no usa para entrenar los datos de cuentas pagadas; el plan gratis de Gemini si, por eso se usa con creditos.
  - Para cambiar la decision o las claves: abrir `infra\office\.env.office` con el Bloc de notas, borrar las lineas que
    empiezan con `LLM_`, guardar y volver a hacer doble clic en `instalar.cmd`; preguntara de nuevo.

## Asistente por WhatsApp (opcional, version 1: solo lectura y solo texto)

Requiere una cuenta de **Meta Business** verificada, una app en https://developers.facebook.com con el producto WhatsApp y un
**numero exclusivo** para el asistente. Cada persona consulta desde su propio chat con ese numero (todavia no en un grupo).

1. Abrir `infra\office\.env.office` con el Bloc de notas y agregar (los valores salen del panel de la app de Meta):
   `WHATSAPP_ENABLED=true`, `WHATSAPP_PHONE_NUMBER_ID=...`, `WHATSAPP_ACCESS_TOKEN=...` (token permanente de un usuario del
   sistema), `WHATSAPP_APP_SECRET=...` y `WHATSAPP_VERIFY_TOKEN=` con una frase larga inventada.
2. Volver a hacer doble clic en `instalar.cmd`. Publica en internet **solo** la direccion del webhook (Tailscale Funnel; la primera
   vez puede pedir activarlo en el panel de Tailscale) y la muestra al final.
3. En Meta, en WhatsApp > Configuracion, pegar esa URL y la misma `WHATSAPP_VERIFY_TOKEN`, y suscribirse al campo `messages`.
4. Cada usuario entra a **Mi cuenta** en la app, escribe su numero y un codigo de su app autenticadora, y queda vinculado.

Un numero no vinculado no recibe respuesta. Desactivar a un usuario le corta el canal. Los mensajes se guardan cifrados 365 dias
y cada consulta queda en la auditoria. Las notas de voz reciben un aviso: el reconocimiento de voz local no esta instalado.

## Respaldos

- Se hacen solos todos los dias a las 13:00 en `Documentos\ORBIT respaldos` (cifrados; se guardan 30 dias). El resultado queda
  en `respaldo.log` dentro de esa carpeta.
- **Copia fuera del PC en Google Drive:** instalar [Google Drive para escritorio](https://www.google.com/drive/download/) e iniciar
  sesion antes de `instalar.cmd`. El instalador encuentra la carpeta "Mi unidad" y cada respaldo se copia ademas a
  `Mi unidad\ORBIT respaldos` (ya cifrado: Google no puede leerlo). Si Google Drive se instala despues, volver a hacer doble clic en
  `instalar.cmd`. El resultado de la copia tambien queda en `respaldo.log`.
- Para comprobar que un respaldo se puede restaurar (no toca los datos reales), en PowerShell:
  `C:\OrbitLegal\infra\office\respaldo.ps1 -Verificar "C:\ruta\db-<fecha>.dump.gpg"`

## Recuperar todo en un PC nuevo (o tras un disco danado)

Se necesita el pendrive con `.env.office` y `respaldo.env`, y los respaldos (de `Mi unidad\ORBIT respaldos` en Google Drive o de un
disco externo). Sin esas dos claves los respaldos no se pueden abrir.

1. En el PC nuevo, hacer los pasos 1 y 2 (Docker Desktop y Tailscale) y descomprimir `orbit-legal.zip` en `C:\OrbitLegal`.
2. Copiar `.env.office` y `respaldo.env` del pendrive a `C:\OrbitLegal\infra\office` **antes** de instalar: asi la instalacion usa
   las mismas claves que cifraron los documentos.
3. Hacer doble clic en `instalar.cmd`. Cuando pida el primer usuario, **cerrar la ventana** sin responder: los usuarios vienen en el
   respaldo.
4. Copiar a una carpeta local (por ejemplo `C:\Restaurar`) los cuatro archivos del respaldo mas reciente que tengan la misma
   marca de fecha: `db-<marca>.dump.gpg`, `files-<marca>.tar.gz.gpg`, `counts-<marca>.txt` y `manifest-<marca>.sha256`. Docker
   no puede leer directamente la unidad de Google Drive.
5. En PowerShell: `C:\OrbitLegal\infra\office\respaldo.ps1 -Restaurar "C:\Restaurar\db-<marca>.dump.gpg"`. Comprueba los
   archivos, reemplaza la base y los documentos, y compara las filas con las del momento del respaldo. El resultado queda en
   `respaldo.log` de esa carpeta.
6. Volver a hacer doble clic en `instalar.cmd` para dejar programado el respaldo y entrar con los usuarios de siempre.

Si la base ya tiene datos, `-Restaurar` se niega para no borrar trabajo por error; para reemplazarla de todos modos se agrega
`-Forzar`. La restauracion se probo con PostgreSQL local; en Docker Desktop todavia no.

## Si algo falla

- **No abre desde el telefono:** revisar que el PC este encendido, con Docker Desktop abierto, y que Tailscale este activo en
  ambos dispositivos.
- **Despues de un corte de luz:** encender el PC e iniciar sesion en Windows; Docker Desktop y la app arrancan solos.
- **Actualizar a una version nueva:** reemplazar los archivos (sin borrar `.env.office` ni `respaldo.env`) y volver a hacer
  doble clic en `instalar.cmd`. Conserva los datos.
