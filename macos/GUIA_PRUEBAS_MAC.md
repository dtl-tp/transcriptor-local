# Guía paso a paso para probar Transcriptor Local en Mac

Esta guía está pensada para que puedas instalar, usar y probar **Transcriptor Local** en tu Mac en menos de 10 minutos, sin necesidad de conocimientos técnicos previos.

> **Privacidad:** Todo funciona **100 % dentro de tu propio Mac**. Ningún audio, nota o transcripción sale hacia internet ni a servidores externos.

---

## 1. Comprueba si tu Mac es compatible (30 segundos)

1. Arriba a la izquierda de la pantalla, haz clic en el icono de la **manzana ()** y elige **Acerca de este Mac**.
2. Comprueba estos dos datos:
   - **Chip:** debe poner **Apple M1, M2, M3 o M4**. *(Esta versión aún no es compatible con Mac antiguos con procesador Intel).*
   - **macOS:** versión **14.2 o superior** (por ejemplo macOS 15, 26 o 27).
3. No necesitas contraseña de administrador ni instalar programas adicionales.

---

## 2. Descarga y descomprime el paquete

1. Descarga el archivo **`Transcriptor-macOS-arm64.zip`** que te hayan compartido.
2. Ve a la carpeta **Descargas** y haz **doble clic** sobre **`Transcriptor-macOS-arm64.zip`**.
3. Se creará automáticamente una carpeta llamada **`Transcriptor-macOS-arm64`**.

---

## 3. Instalación paso a paso

1. Abre la carpeta **`Transcriptor-macOS-arm64`**.
2. Busca el archivo llamado **`instalar_mac.command`**.
3. Haz **clic derecho** encima de **`instalar_mac.command`** *(o mantén pulsada la tecla **Control** mientras haces clic)* y elige **Abrir**.
4. Si macOS muestra una ventana preguntando si quieres abrirlo porque procede de internet, pulsa **Abrir**.
5. Se abrirá una ventana con texto sobre fondo negro (es el asistente de instalación automático). Espera unos segundos sin cerrarla hasta que veas al final uno de estos dos mensajes:
   - **`[OK] INSTALACIÓN OPCIÓN A COMPLETADA EXITOSAMENTE`**: instalación estándar lista.
   - **`[OK] INSTALACIÓN OPCIÓN B COMPLETADA`**: el propio instalador detectó restricciones de seguridad corporativa en el equipo y dejó preparado un acceso alternativo en tu **Escritorio** llamado **`Iniciar Transcriptor.command`**.

---

## 4. Cómo abrir la aplicación por primera vez

### Si se instaló en modo normal (Opción A)
1. Abre **Finder** (el icono de la cara sonriente azul en el Dock).
2. En la barra de menú de arriba del todo de la pantalla, pulsa **Ir → Inicio** *(o pulsa `Cmd ⌘ + Shift ⇧ + H`)*.
3. Entra en tu carpeta **Aplicaciones** y haz doble clic en **`Transcriptor`**.
4. Pasados 2 o 3 segundos se abrirá automáticamente tu navegador en la dirección **`http://127.0.0.1:8765`**.

> **¿Qué pasa si macOS bloquea la aplicación al intentar abrirla?**
> Como esta versión de pruebas aún no tiene firma comercial de Apple, macOS puede mostrar un aviso de seguridad (*"No se puede abrir porque no se puede verificar el desarrollador"*):
> 1. Pulsa **OK** o **Listo** para cerrar el aviso.
> 2. Abre **Ajustes del Sistema** (icono de engranajes) → entra en **Privacidad y Seguridad**.
> 3. Baja hasta abajo del todo: verás un mensaje indicando que se bloqueó *Transcriptor* junto a un botón que dice **"Abrir igualmente"**. Púlsalo y confirma con tu huella o contraseña.
>
> **¿Y si el ordenador de empresa sigue sin dejarte abrirla?**
> Usa la instalación alternativa (Opción B) en 20 segundos:
> 1. Pulsa **`Cmd ⌘ + Espacio`**, escribe **Terminal** y pulsa **Enter**.
> 2. Escribe `bash ` *(con un espacio al final, **sin pulsar Enter todavía**)*.
> 3. Arrastra el archivo **`instalar_mac.command`** desde tu carpeta de Descargas hasta dentro de esa ventana de Terminal.
> 4. Escribe un espacio y añade `--local-build` al final, y pulsa **Enter**.
> 5. Cuando termine, ya podrás abrir siempre la app haciendo doble clic en **`Iniciar Transcriptor.command`** en tu **Escritorio**. *(Si ves una ventana de Terminal abierta mientras la usas, déjala minimizada; no la cierres hasta terminar)*.

### Si se instaló en modo alternativo (Opción B)
1. Ve a tu **Escritorio** y haz **doble clic** en **`Iniciar Transcriptor.command`** *(la primera vez quizá tengas que hacer clic derecho → Abrir)*.
2. Se abrirá el navegador automáticamente en **`http://127.0.0.1:8765`**.

---

## 5. Aceptar los permisos de audio (Paso obligatorio)

La primera vez que pulses para grabar una reunión virtual, macOS te pedirá **dos permisos**:

1. **Acceso al Micrófono:** pulsa **Permitir** *(sirve para grabar tu propia voz)*.
2. **Grabación de pantalla y audio del sistema:** pulsa **Permitir**.
   - **Nota importante:** Aunque Apple agrupe el permiso bajo ese nombre, esta aplicación **solo captura el audio** de la llamada para oír a tus compañeros; **no graba ni ve tu pantalla**.

### Si rechazaste alguno sin querer o notas que no graba a los demás
1. Abre **Ajustes del Sistema → Privacidad y Seguridad**.
2. Entra en **Micrófono** y activa el interruptor de **Transcriptor** *(o de **Terminal** si usas la Opción B)*.
3. Vuelve atrás, entra en **Grabación de pantalla y audio del sistema** *(o *Solo grabación de audio del sistema*)* y activa ese mismo interruptor.
4. En la web de Transcriptor, pulsa el botón rojo **`⏹️ Detener y Salir`** (abajo a la izquierda) y vuelve a abrir la app para que tome los permisos nuevos.

---

## 6. Pruebas recomendadas (10 minutos en total)

Te pedimos que hagas estas **4 pruebas sencillas en orden** para confirmar que todo va fino en tu Mac:

### Prueba 1 — Audio por altavoces del Mac (30 segundos)
1. Pon un vídeo cualquiera con voz en el ordenador (por ejemplo, una noticia o YouTube) sonando por los **altavoces del Mac**.
2. En la web de Transcriptor, pulsa el botón azul **`+ Nueva Reunión`**.
3. Elige el modo **Llamada Virtual (Teams/Meet)** y comienza la grabación.
4. Habla en voz alta unos 10 segundos y deja que el vídeo suene otros 10 segundos.
5. Mira la parte superior derecha de la pantalla y comprueba que se mueven **las dos barras de volumen**:
   - **`Mic (Tú)`** cuando hablas tú.
   - **`Llamada`** cuando suena el vídeo.
6. Pulsa **`Finalizar Grabación`** y luego **`🚀 Procesar Ahora`**.
7. Cuando termine de procesar (tarda unos segundos), comprueba:
   - Dale al **Play** en **Audio Grabado** y prueba el botón **`🔊 Modo: Centrado`** para comprobar cómo se escucha.
   - Haz clic en la pestaña **`🗣️ Transcripción Original con Oradores`** y comprueba si aparecen tanto **`Tú`** como **`Interlocutor`** con sus minutos/segundos.
   - Pulsa el botón **`⬇️ Descargar Transcripción (.md)`** y confirma que se descarga el archivo.

### Prueba 2 — Llamada real con auriculares Bluetooth (AirPods o cascos)
1. Conecta tus auriculares Bluetooth **antes** de empezar la llamada.
2. Haz una llamada corta (unos 60 segundos) por Teams, Google Meet o Zoom en la que habléis tú y otra persona.
3. Grábala y procésala como en la Prueba 1.
4. Comprueba si:
   - Se escuchan y transcriben **las dos voces** sin cortes.
   - Las dos voces quedan **sincronizadas** (sin varios segundos de retraso entre tu voz y la de tu compañero).

### Prueba 3 — Dos grabaciones seguidas sin cerrar la app
1. Graba unos 15 segundos de prueba y pulsa **`Finalizar Grabación`**.
2. Sin cerrar la ventana del navegador, pulsa enseguida **`+ Nueva Reunión`** de nuevo y graba otros 15 segundos.
3. Comprueba que la segunda grabación funciona normal y se puede detener y procesar sin atascarse.

### Prueba 4 — Cierre limpio
1. En el menú lateral izquierdo abajo del todo, pulsa el botón rojo **`⏹️ Detener y Salir`**.
2. Comprueba que la aplicación se cierra correctamente (si recargas la pestaña del navegador, ya no cargará).

---

## 7. Cómo enviarnos tus resultados y el archivo de registro (Logs)

### Paso A — Rellena y envíanos esta plantilla rápida
Copia estas líneas y responde brevemente al lado de cada punto:

```text
- Modelo de Mac y versión de macOS (ej. MacBook Air M1, macOS 27.0.1):
- Cómo se instaló (Opción A / Opción B --local-build / ¿salió algún bloqueo?):
- Prueba 1 (Altavoces + barras de volumen + descarga .md): OK / Falló (detalles)
- Prueba 2 (Auriculares Bluetooth + sincronización + ambas voces): OK / Falló (detalles)
- Prueba 3 (Dos grabaciones seguidas): OK / Falló (detalles)
- Prueba 4 (Cierre limpio con Detener y Salir): OK / Falló (detalles)
- Comentarios o sensaciones de uso:
```

### Paso B — Adjunta el archivo de registro técnico (`transcriptor_service.log`)
Este archivo solo guarda mensajes técnicos del funcionamiento interno de la aplicación; **no contiene grabaciones de audio ni el texto de tus actas**.

Elige la forma que te resulte más cómoda para obtenerlo:

#### Forma 1 — Desde la propia aplicación (la más rápida, si la web te abre)
1. En la barra lateral izquierda abajo, pulsa **`📋 Logs de Diagnóstico`**.
2. Copia todo el texto que aparece en pantalla y pégalo en un mensaje o documento.

#### Forma 2 — Desde el Finder (sin usar comandos, si ya cerraste la app o no abre)
1. Abre **Finder** (el icono de la cara sonriente azul).
2. Pulsa en tu teclado **`Cmd ⌘ + Shift ⇧ + G`** *(o arriba en el menú: **Ir → Ir a la carpeta…**)*.
3. Copia y pega exactamente esta ruta en la cajita que aparece y pulsa **Enter**:
   ```text
   ~/Library/Application Support/Transcriptor/data
   ```
4. Verás un archivo llamado **`transcriptor_service.log`**. Adjúntalo en tu respuesta junto con la plantilla de arriba.

---

## 8. Cómo desinstalarlo si en el futuro quieres quitarlo

1. Abre la carpeta que descomprimiste al principio (**`Transcriptor-macOS-arm64`**).
2. Haz clic derecho sobre **`desinstalar_mac.command`** → **Abrir**.
3. El asistente cerrará la aplicación si estaba abierta, eliminará el programa y te preguntará si deseas conservar o borrar tus actas y audios guardados.
