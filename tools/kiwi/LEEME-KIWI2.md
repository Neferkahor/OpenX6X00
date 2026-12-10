# KiwiSDR 2 — X6100 / OpenX6X00 0.3.14

Actualización personal experimental. Añade cascada y controles al cliente KiwiSDR;
no se ha probado esta versión en una radio física. La primera versión sí fue
probada por el usuario, que confirmó audio y sintonía y detectó el fallo del dial.

## Cambios

- **Dial corregido:** KiwiSDR consume el giro antes de que el manejador principal
  cambie el VFO de RF. Incluye una prueba del manejador real, con VFOs observables.
- **Servers:** lista pública con nombre, ubicación, kilómetros y usuarios/capacidad.
  Orden por distancia geodésica desde GPS de la radio, posición del teléfono o
  centro del locator configurado, en ese orden. Las distancias son aproximadas.
- **Cascada:** datos reales de W/F, unos cuatro refrescos por segundo como máximo,
  con escala de frecuencias, cursor y sintonía al tocar. No es una FFT de audio.
- **AGC:** slow/fast/off, umbral y ganancia manual cuando AGC está desactivado.
- **S-meter remoto:** lectura S/dBm dentro del módulo. El medidor superior del
  firmware sigue correspondiendo al receptor local.
- **Frecuencia directa:** tocar el texto de frecuencia para introducir MHz.

La cascada usa una segunda conexión WebSocket con el mismo identificador que el
audio. Si un servidor no ofrece cascada, el audio sigue disponible. El nivel de
color es orientativo, no una medición calibrada. El S-meter viene del metadato SND.

## Instalar sobre tu KiwiSDR anterior

No hace falta volver a la versión oficial: el instalador reconoce el binario exacto
de `0.3.14-kiwi` que te entregué, además de la `0.3.14` oficial. Rechaza 0.3.13,
otras versiones, binarios modificados o una actualización todavía pendiente.

Conserva una copia de la microSD/configuración antes de la prueba física. Copia estos
dos archivos a una misma carpeta de la radio mediante SCP/SFTP:

- `install_partial.py` (el nuevo, incluido en este ZIP)
- `OpenX6X00-x6100-v0.3.14-kiwi2-update.tar.gz`

En esa carpeta de la radio, primero comprobar:

```sh
python3 install_partial.py OpenX6X00-x6100-v0.3.14-kiwi2-update.tar.gz
```

Si muestra `Preflight OK`, aplicar como root:

```sh
python3 install_partial.py OpenX6X00-x6100-v0.3.14-kiwi2-update.tar.gz --install
```

Se reemplazan sólo GUI, helper Kiwi y versión, mediante el actualizador original.
El paquete es personal y no lleva firma oficial: la excepción para instalar sin
firma se crea sólo durante la invocación y se retira al terminar si la creó el
instalador. No se sustituye la clave pública. Una excepción preexistente se conserva;
un corte o SIGKILL en ese intervalo puede impedir su limpieza.

## Usar

**APP > KiwiSDR**, página principal:

- **Connect/Stop:** conectar o parar.
- **Servers:** abrir el directorio. Mantener pulsado permite URL manual.
- **Mode:** USB, LSB, AM, CW.
- **Controls:** segunda página de controles.
- **Filter:** filtros como en la primera versión.

La cascada y la frecuencia mostradas dentro del módulo corresponden al receptor
remoto. Su dial no cambia el VFO local. La frecuencia local que ya cambió con la
versión anterior NO se restaura automáticamente: compruébala antes de transmitir.
El módulo no solicita TX; el PTT físico sigue funcionando y corta la escucha.

**Controls:**

- **AGC:** alterna slow / fast / off; mantener pulsado edita el umbral (-120..0).
- **Gain:** 0..100; la ganancia manual sólo tiene efecto con AGC off.
- **Zoom:** aumenta, de 0 a 14 y vuelve a 0; mantener pulsado disminuye.
- **Step/Freq:** cambia el paso del dial; mantener pulsado abre frecuencia en MHz.
- **Back / ESC:** volver a la página principal.

También se puede tocar la frecuencia para escribirla o tocar la cascada para
sintonizar en la posición indicada. No hay integración de audio FT8 en esta versión.

**Lista de servidores:**

- Dial o flechas/MFK: mover la selección.
- Tocar una fila o **Select**: guardar receptor y volver; **Connect** inicia la escucha.
- **Refresh:** actualizar el directorio.
- **Manual URL:** introducir una dirección a mano.
- **Page -/+**: página anterior; mantener pulsado, página siguiente.
- **Back / ESC:** cerrar la lista.

Se usan páginas internas de 64 filas para respetar los límites gráficos de LVGL.
El directorio consultado durante el desarrollo contenía 831 receptores utilizables;
la cantidad cambia. Los datos de ocupación son una instantánea, no una prueba de
conectividad ni una garantía de canal libre.

El origen de distancia se indica en el pie. Sin GPS/posición/locator válido, muestra
`? km` y ordena por ubicación; configura tu QTH para ordenar por distancia.

La lista se descarga bajo demanda desde `https://cdn.aethersdr.com/kiwi.json` y se
guarda en `/mnt/kiwi_directory.json` durante una hora. Si la actualización falla,
se reutiliza la copia anterior indicándolo. Sin copia e Internet disponible, queda
la entrada manual. La posición se usa LOCALMENTE para calcular distancias; no se
incluye en la solicitud al directorio. No se sondean todos los receptores.

## Reversión

```sh
/usr/sbin/x6100-update rollback
```

Devuelve los archivos de la instalación anterior inmediata: si actualizas desde
KiwiSDR 1, vuelve a KiwiSDR 1; si instalas desde la oficial, vuelve a la oficial.
Se ha comprobado el paquete real v1 -> v2 -> v1 con el actualizador original en un
directorio temporal. No equivale a una prueba de recuperación en hardware.

## Comprobaciones y límites

- Compilación completa ARMv7/Cortex-A7 hard-float con RADE/FreeDV V1 conservado.
- Enlace revisado contra las bibliotecas de la imagen oficial.
- Sesión simultánea SND y W/F, misma identidad, audio, cambio AGC y zoom: probada
  con servidor simulado y el Python ARM de la imagen original bajo QEMU.
- Geometría de frecuencias de W/F, compresión no admitida, normalización, distancias,
  caché, privacidad de origen y dial exclusivo cubiertos por pruebas.
- Lectura ARM de una instantánea real del directorio: 831 filas.
- Instalador: integridad y preflight de las dos bases conocidas y reversión del
  binario real probados. Los resultados se incluyen en comprobaciones/.

Falta verificar en tu radio la pantalla real, controles táctiles, audio continuo,
latencia, CPU, Bluetooth, comportamiento al perder conexión y corte por TX.
Las fuentes completas se ofrecen en un archivo separado; el parche está incluido.
