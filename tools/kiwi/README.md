# Manual release 4.1.1

For this release use [MANUAL-RELEASE.md](MANUAL-RELEASE.md) and the LEEME.md included in your model ZIP. Older notes below describe earlier experimental deliveries.

# KiwiSDR 4.1 — X6100 y X6200

Instrucciones vigentes: [LEEME-KIWI4.1.md](LEEME-KIWI4.1.md).
Dos compilaciones y paquetes separados; autenticación compartida de audio y cascada.

## Documentación histórica

# KiwiSDR 4

Instrucciones vigentes: [LEEME-KIWI4.md](LEEME-KIWI4.md).
Indicativo y contraseña de acceso para audio y cascada.

## Documentación histórica

# KiwiSDR 2

La segunda versión añade directorio, cascada, AGC, S-meter y corrige el dial.
Las instrucciones vigentes están en tools/kiwi/LEEME-KIWI2.md.

# KiwiSDR para OpenX6X00 — prototipo de código fuente

Aplicación nueva en **APP > KiwiSDR**, sin cascada. El receptor remoto se elige por URL;
no busca automáticamente servidores ni ocupa canales hasta pulsar Connect.

## Controles

- F1 Connect/Stop: conectar o desconectar.
- F2 Server: URL, por ejemplo `http://receptor:8073` o una dirección HTTPS con certificado válido.
- F3 Mode: USB, LSB, AM y CW.
- F4 Step: 10, 100, 1000 o 10000 Hz por paso del dial.
- F5 Filter: SSB 2400/2700/3000 Hz; AM 4000/6000 Hz; CW 500/1000 Hz.
- Dial principal: frecuencia del receptor remoto. VOL: volumen habitual de la radio.
- ESC o salir de la aplicación: desconectar y devolver el audio a la radio local.

En SSB el corte cercano a la portadora es 300 Hz; Filter indica el extremo lejano
(por ejemplo, USB 300–2700 Hz). En AM y CW indica la anchura total. CW usa una banda
alrededor de 700 Hz de audio; la frecuencia del dial remoto es la referencia de portadora
suprimida del protocolo Kiwi, por lo que un tono de 700 Hz queda desplazado 700 Hz.

La frecuencia remota inicial es 7.100 MHz LSB. El dial remoto **no modifica la frecuencia
local de RF**. La aplicación no solicita transmisión. Si se transmite con los controles
locales, el mecanismo de audio existente corta la escucha y el cliente termina su sesión.
“RX only” se refiere al Kiwi; no desactiva el transmisor físico de la X6100.

## Arquitectura

`src/dialog_kiwi.c`: ventana LVGL, dial, controles, proceso auxiliar y audio. Un hilo
recibe PCM y lo entrega a `audio_listen_*` con un usuario de audio independiente.
Se integra en las reglas existentes de prioridad de voz y corte por TX.
El helper no toca el hardware ni tiene acceso a PTT/CAT.

`rootfs/usr/sbin/x6100-kiwi`: cliente Python 3 sin paquetes externos. Implementa el
upgrade WebSocket, máscara de cliente, fragmentación, ping/pong y keepalive de Kiwi.
Solicita audio mono PCM sin compresión, convierte la endianidad y remuestrea a 44100 Hz
por interpolación lineal con fase continua. Recibe cambios de sintonía por stdin.
stdout contiene PCM signed 16-bit little-endian; stderr contiene el estado.
Los sockets TLS validan certificados con el almacén del sistema.

La URL queda guardada en `/mnt/kiwi_server` (o BOARD_DATA en el host). La conexión se
cierra al salir, en Stop, ante error o al transmitir. No hay reconexión automática,
telemetría ni exploración de receptores. Una sesión ocupa un canal del Kiwi elegido.

## Aplicar el parche

Base revisada: https://github.com/Guru-RF/OpenX6X00
Commit: `0262243ac84637dc4289b3324e6dc3533930f1af`.
La expresión “última versión” cambia: este parche corresponde a ese commit, no acredita
que coincida con la versión instalada en una radio concreta.

En un checkout limpio de esa base:

```sh
git apply --check /ruta/openx6x00-kiwi.patch
git apply /ruta/openx6x00-kiwi.patch
```

El archivo ZIP contiene además `files/` con los archivos nuevos y modificados, la licencia
del proyecto y este documento. No hace falta copiar `files/` si se aplica el parche.

## Compilar

No se entrega una imagen SD ni un ejecutable ARM. Para construir una imagen para la
X6100 hay que seguir `buildroot/README.md` del proyecto base usando el árbol con el
parche aplicado; comprobar que el proceso usa este checkout y no una copia limpia del
repositorio remoto. El instalador CMake de rootfs ya incluye el nuevo helper ejecutable.
Se necesita Python 3 en la imagen; HTTPS necesita además ssl y certificados raíz.

Para un build de desarrollo en Linux con las dependencias de `host/README.md`:

```sh
host/build.sh build
```

Este entorno no tiene instaladas todas las dependencias ni el SDK ARM, de modo que no se
ha compilado/enlazado la aplicación completa. La revisión de sintaxis de la nueva ventana
sí se hizo con las cabeceras reales de LVGL y liquid-dsp; no equivale a ese build completo.

## Pruebas ejecutadas

```sh
python3 tools/kiwi/test_client.py -v
make -C tools/audio_owner
make -C tools/apps_hide
```

- 5 pruebas Python: filtros/offset, URLs, continuidad del remuestreo entre paquetes,
  fragmentación/ping/límites y sesión completa con Kiwi simulado (handshake, configuración,
  PCM, cambio en vivo de frecuencia/modo/filtro y cierre).
- 136 comprobaciones del propietario de audio, incluidas las de Kiwi.
- 4970 comprobaciones de las aplicaciones visibles/ocultas y su correspondencia con los menús.
- Revisión de sintaxis de `dialog_kiwi.c`, `apps_menu.c` y `screen_main.c` con GCC.
  La cabecera existente `params/types.h` produce un aviso de comentario ajeno al cambio.

No se usaron receptores públicos para las pruebas. No se ha comprobado en hardware,
ni medido el consumo de CPU o la calidad de audio de esta implementación en ARM.

## Límites de esta primera versión

Sin cascada, mapa, directorio, favoritos, acceso con contraseña, IQ, ADPCM, grabación,
S-meter remoto, cambio de volumen remoto ni sintonía compartida con el VFO RF.
No se siguen redirecciones HTTP: usar directamente la dirección final del receptor.
Los receptores ocupados o protegidos devuelven un error sin intentos de eludir sus límites.
Las restricciones y el ancho de banda disponible del Kiwi seleccionado siguen aplicándose.
El audio PCM sin compresión consume más red que el cliente web habitual.

## Validación pendiente en la radio

1. Construir y arrancar desde una microSD de prueba conservando la instalación actual.
2. Verificar que abre APP > KiwiSDR y permite escribir la URL de un receptor autorizado.
3. Escuchar audio, sintonizar con el dial, cambiar modos/filtros y comprobar el volumen.
4. Confirmar que salir o perder Wi-Fi libera el audio; probar reconexión manual.
5. Comprobar el corte por TX con carga ficticia y la devolución del audio local.
6. Revisar uso de CPU, latencia y auriculares Bluetooth antes de uso habitual.

Referencias del protocolo consultadas: cliente oficial
https://github.com/jks-prv/kiwiclient (`kiwi/client.py`). La implementación añadida es nueva;
no se han copiado sus bibliotecas ni se requiere NumPy.
