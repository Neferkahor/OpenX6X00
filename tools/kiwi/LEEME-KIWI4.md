# KiwiSDR 4 — X6100 / OpenX6X00 0.3.14

Nueva versión personal experimental, compilada para ARM. No es una publicación oficial.

## Novedades

- Indicativo editable, inicialmente tomado del configurado en la radio. Se guarda
  por separado en /mnt/kiwi_user y no cambia el indicativo general de la estación.
- Contraseña de acceso a receptores privados/canales reservados. Audio y cascada
  envían las mismas credenciales. Se usa el tipo de acceso protegido del protocolo Kiwi.
- Contraseña oculta al escribir. Mantener Password abre el editor con texto visible.
- La contraseña no se guarda en disco, argumentos del proceso ni registros.
  Permanece durante la apertura de KiwiSDR; se borra al seleccionar receptor, pulsar
  Clear key o salir de la aplicación. Desconectar/conectar conserva la clave para reintentar.
- Mensajes específicos para rechazo de contraseña, receptor lleno y receptor fuera de servicio.
- Conserva las funciones de KiwiSDR3: dial remoto independiente, lista de receptores,
  audio, cascada, zoom, AGC y S-meter.

## Uso

1. Abre APP > KiwiSDR y selecciona el receptor.
2. Mantén F1 (Connect/Stop) para abrir Acceso.
3. Callsign permite editar el indicativo. Vacío envía el nombre OpenX6X00-Kiwi.
4. Password permite introducir la contraseña. Mantén Password si necesitas verla.
5. Back vuelve al menú principal; pulsa Connect/Stop para conectar.

La clave admite hasta 64 caracteres ASCII imprimibles, incluidos espacios y símbolos;
el indicativo hasta 32 letras, números, / y -. No se permite guardar claves por receptor
ni reconexión automática en esta revisión. La contraseña debe ser la de acceso de
oyentes al KiwiSDR, no la contraseña administrativa. El servidor decide disponibilidad
y permisos. Usa HTTPS cuando el receptor lo ofrezca si necesitas cifrar la conexión.

## Instalación

Sólo para X6100 con OpenX6X00 oficial 0.3.14 o los binarios exactos de las entregas
personales KiwiSDR 1, 2 o 3. No es compatible con X6200 ni con otras compilaciones.
Usa el instalador NUEVO de este ZIP. Copia install_partial.py y el paquete
OpenX6X00-x6100-v0.3.14-kiwi4-update.tar.gz a /mnt/kiwi en la radio.

Primero comprobar:

```sh
cd /mnt/kiwi
python3 install_partial.py OpenX6X00-x6100-v0.3.14-kiwi4-update.tar.gz
```

Sólo si indica Preflight OK, instalar:

```sh
python3 install_partial.py OpenX6X00-x6100-v0.3.14-kiwi4-update.tar.gz --install
```

Reemplaza GUI, ayudante Kiwi y versión mediante el actualizador original.
No modifica kernel, firmware base ni imagen de tarjeta. El paquete personal carece
 de firma oficial. El instalador habilita temporalmente paquetes sin firma y retira
la excepción al terminar si la creó él; un corte puede interrumpir la limpieza.

Reversión a la instalación inmediatamente anterior:

```sh
/usr/sbin/x6100-update rollback
```

El actualizador conserva una instalación anterior. Para guardar una copia completa,
respalda antes la microSD.

## Verificación y límites

- 32 pruebas offline correctas, incluyendo sesión con audio y cascada usando la
  misma contraseña con espacios y símbolos, indicativo portable, transporte privado
  por tubería, rechazo de entradas malformadas, acceso público, controles y paquete.
- Las pruebas de subprocesos se repitieron con el Python ARM de la imagen bajo QEMU.
- GUI ARM hard-float compilada. Cargador y símbolos contrastados con 42 bibliotecas
  originales: ningún símbolo obligatorio ausente, sin RPATH/RUNPATH de construcción.
- Paquete real KiwiSDR3 -> KiwiSDR4 -> KiwiSDR3: los tres archivos se restauran
  byte a byte con el actualizador original en un directorio temporal.
- No probado físicamente en X6100. Falta validar teclado/pantalla y acceso a un
  KiwiSDR privado real, por ejemplo el de Joan. No se afirma compatibilidad X6200.

Se incluyen comprobaciones y un parche incremental contra los fuentes KiwiSDR3.
Los fuentes completos de KiwiSDR4 se entregan por separado.
