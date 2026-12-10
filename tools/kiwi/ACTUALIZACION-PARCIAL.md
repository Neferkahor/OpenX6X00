# KiwiSDR: actualización parcial para OpenX6X00 X6100

**Actualización: interfaz ARM compilada y paquete personal generado.**
Este documento describe las herramientas de construcción. Para instalar el binario,
seguir LEEME.md del paquete compilado. No es una imagen de microSD.
No se han modificado archivos de ninguna radio.

## Versión compatible

Base oficial exacta **v0.3.14**. Se ha comprobado el parche contra ese tag.
Una radio v0.3.13 NO es compatible con este paquete; el instalador la rechaza.
No basta con cambiar el número en el manifiesto: para v0.3.13 habría que portar y
compilar la integración sobre esa base y validar sus dependencias.

La firma ECDSA del paquete oficial X6100 v0.3.14 se verificó con la clave pública
incluida en ese tag. Las huellas de interfaz y versión resultantes están en
`tools/kiwi/official-base-v0314.json`.

## Qué se actualizaría

Sólo estos tres archivos, mediante el actualizador original:

1. `/usr/sbin/x6100_gui`: interfaz con APP > KiwiSDR.
2. `/usr/sbin/x6100-kiwi`: cliente independiente de red/audio.
3. `/usr/share/x6100/app-version`: identificación de la versión personal.

El tercer archivo debe estar en el manifiesto para que la recuperación también
restaure el número de versión. No se incluyen kernel, controladores, firmware base,
claves de actualización, configuración SSH ni scripts de arranque.

## Preparar el código

Con Git y un checkout nuevo:

```sh
git clone --branch v0.3.14 --recurse-submodules https://github.com/Guru-RF/OpenX6X00.git OpenX6X00-kiwi
cd OpenX6X00-kiwi
git apply --check /ruta/openx6x00-kiwi-v0314.patch
git apply /ruta/openx6x00-kiwi-v0314.patch
```

El archivo ZIP incluye además `files/` con los archivos añadidos y modificados.
Aplicar el parche es suficiente; no copiar además esa carpeta.

## Compilar sólo la aplicación

Hace falta **un SDK/árbol Buildroot ya construido y compatible con la imagen X6100
v0.3.14**, con compilador ARM hard-float y sus bibliotecas. El compilador ARM por sí
solo no es suficiente. El host necesita CMake y las herramientas indicadas por el
proyecto. El binario entregado se construyó con un entorno cruzado reconstruido: GCC ARM
Bootlin 11.3.0, runtime oficial 0.3.14 y cabeceras de desarrollo; ver BUILD-INFO.md.
Se ha completado el enlace y su comprobación ABI. Sigue pendiente una prueba física.

No se encontró un SDK descargable entre los assets de las publicaciones consultadas;
el SDK deberá obtenerse del árbol de construcción correspondiente. Una vez disponible,
se compila solamente `x6100_gui`, sin generar ni grabar una imagen SD:

```sh
tools/kiwi/build_partial.sh \
  /ruta/absoluta/Buildroot/host \
  /ruta/absoluta/OpenX6X00-x6100-v0.3.14-update.tar.gz \
  /ruta/absoluta/salida-nueva
```

El script exige que HEAD sea el tag v0.3.14, configura CMake con el toolchain del SDK,
compila el target de la interfaz y llama al empaquetador mínimo. No modifica la radio.
No incluye un SDK, ni lo descarga ni ejecuta `relocate-sdk.sh` por ti: un SDK trasladado
debe estar correctamente preparado siguiendo sus instrucciones.

Paquete oficial usado como referencia:
https://github.com/Guru-RF/OpenX6X00/releases/download/v0.3.14/OpenX6X00-x6100-v0.3.14-update.tar.gz

El empaquetador rechaza binarios de PC, archivos pequeños o ejecutables sin las marcas
de la integración Kiwi. Verifica la firma del paquete oficial y las huellas de sus
archivos antes de usarlo como referencia. No fabrica un paquete si falta la interfaz.

## Instalación, cuando exista un paquete compilado

Copiar a la radio el `.tar.gz` generado y `install_partial.py`. La primera ejecución
hace sólo comprobaciones:

```sh
python3 install_partial.py OpenX6X00-x6100-v0.3.14-kiwi-update.tar.gz
```

Comprueba modelo en el device tree, versión exacta, huellas del GUI y versión originales,
contenido y permisos de los tres archivos, espacio disponible y ausencia de otra
actualización pendiente. No aplica cambios sin `--install`.

```sh
python3 install_partial.py OpenX6X00-x6100-v0.3.14-kiwi-update.tar.gz --install
```

La instalación requiere root. El paquete personal NO lleva la firma del mantenedor.
El instalador usa temporalmente la excepción de paquetes sin firma que ya ofrece
OpenX6X00, sólo durante la invocación del actualizador, y la retira al terminar si la
creó. No cambia la clave pública del sistema. Si la excepción ya existía, conserva
la decisión previa del usuario. La limpieza normal no está garantizada si se corta
la alimentación o se mata el instalador con SIGKILL justo en ese intervalo.

El actualizador original conserva los archivos anteriores. Para volver:

```sh
/usr/sbin/x6100-update rollback
```

El retroceso se ha probado con archivos temporales, no con el hardware. La actualización
oficial siguiente podría sustituir el GUI personal y quitar KiwiSDR.

## Comprobaciones realizadas

- 5 pruebas del cliente con un Kiwi simulado: audio, protocolo y cambio de sintonía.
- 9 pruebas del empaquetador/instalador: versión/modelo incorrectos, interfaz alterada,
  actualización pendiente, integridad, conjunto limitado de archivos y recuperación
  mediante el código del actualizador original (restaura GUI y versión; quita helper).
- 136 comprobaciones de prioridad de audio.
- 4970 comprobaciones de menús visibles/ocultos.
- Revisión sintáctica GCC de la ventana nueva con cabeceras reales.

Las pruebas que necesitan un ELF utilizan una fixture sintética en un directorio
temporal; esos archivos NO se entregan ni son ejecutables.

**Pendiente:** prueba en microSD/radio y validación de audio, dial, Wi-Fi y corte por TX.
