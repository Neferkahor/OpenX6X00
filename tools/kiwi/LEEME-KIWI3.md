# KiwiSDR 3 — X6100 / OpenX6X00 0.3.14

Actualización personal experimental: compilada para ARM y comprobada bajo QEMU;
esta revisión aún necesita la prueba de pantalla en tu radio.

## Correcciones respecto a KiwiSDR 2

- Fondo opaco y pausa de los gráficos locales mientras KiwiSDR está abierto.
  Al salir se reactivan la cascada y el espectro locales.
- Zoom efectivo y máximo del servidor, leídos de cada trama de cascada. El control
  respeta el máximo recibido; durante un cambio muestra el zoom efectivo -> solicitado.
- Ganancia clara: AGC slow/fast muestra Gain AUTO; AGC OFF muestra Manual gain.
- No se leen nuevas tramas antiguas de cascada cuando está desconectado.
- Se conserva el dial exclusivo del SDR remoto confirmado en tu radio, la lista
  por distancia, los controles y RADE/FreeDV V1.

## Instalación

Acepta los binarios exactos que te entregué de KiwiSDR 1 y 2, además de la versión
0.3.14 oficial. Usa el NUEVO install_partial.py que acompaña a este paquete.
Copia el instalador y el archivo de actualización a /mnt/kiwi de la radio.

Comprobar primero:

```sh
cd /mnt/kiwi
python3 install_partial.py OpenX6X00-x6100-v0.3.14-kiwi3-update.tar.gz
```

Después de Preflight OK, aplicar:

```sh
python3 install_partial.py OpenX6X00-x6100-v0.3.14-kiwi3-update.tar.gz --install
```

Se reemplazan sólo GUI, helper Kiwi y versión con el actualizador original.
El paquete no tiene firma oficial. El instalador crea la excepción temporal para
paquetes sin firma y la retira al terminar si la creó él; un corte o SIGKILL puede
interrumpir esa limpieza. No cambia la clave pública ni reflashea el firmware.

## Reversión

```sh
/usr/sbin/x6100-update rollback
```

Sólo conserva la instalación anterior inmediata: instalar encima de KiwiSDR 2
permite volver a KiwiSDR 2; no conserva además la oficial como segundo respaldo.
Para conservar tu instalación completa antes de actualizar, copia la microSD.

## Verificación

27 pruebas: audio, WebSocket, sintonía, AGC, geometría y zoom del servidor,
directorio, dial y validación del instalador. Los subprocesos del helper se han
probado con el Python ARM de la imagen oficial bajo QEMU. Cargador y símbolos
comprobados contra las bibliotecas originales: sin dependencias ausentes.
Paquete real KiwiSDR 2 -> 3 -> 2 probado con el actualizador original en una carpeta
temporal; los tres archivos se restauran byte a byte. Informes en comprobaciones/.
Esto no sustituye la comprobación física de pantalla, audio continuo y controles.

Las fuentes completas se ofrecen por separado; se incluye un parche contra la
base oficial v0.3.14 (8b190f0fbf87e5d01cba636324728458fd04e181).
