# KiwiSDR 4.1 — X6100 y X6200 / OpenX6X00 0.3.14

Hay dos compilaciones y dos paquetes distintos. Usa exclusivamente el de tu modelo.
Esta es una versión personal experimental, no una publicación oficial del proyecto.
Sustituye a la entrega KiwiSDR4 que sólo admitía X6100.

## Funciones

Conserva audio, cascada, zoom, AGC, S-meter, lista por distancia y dial remoto
independiente. Añade el indicativo editable y la contraseña de acceso solicitados por Joan.

En APP > KiwiSDR, elige primero el receptor. Mantén F1 (Connect/Stop) para abrir
Acceso. Callsign edita el indicativo; Password edita la clave oculta. Mantén Password
para abrir el editor con texto visible. Back vuelve al menú principal; Connect/Stop conecta.

El indicativo inicial viene de la configuración de la radio y se guarda por separado
en /mnt/kiwi_user, sin cambiar el indicativo general. Vacío envía OpenX6X00-Kiwi.
La contraseña sólo permanece en memoria mientras está abierta la aplicación; se borra
al elegir receptor, pulsar Clear key o salir de KiwiSDR. Parar/conectar conserva la clave
para reintentar. No se guarda en argumentos, registros ni archivos. Audio y cascada
usan las mismas credenciales. Clave de oyente, no la clave administrativa del KiwiSDR.
Máximos: clave de 64 caracteres ASCII imprimibles (espacios y símbolos admitidos),
indicativo de 32 letras, números, / o -. No hay reconexión automática.
Usa HTTPS si el receptor lo ofrece para cifrar la conexión.

## Compatibilidad

| Paquete | Base admitida | Control de hardware |
| --- | --- | --- |
| X6100 | Oficial 0.3.14 o los binarios exactos de KiwiSDR 1, 2, 3 o 4 entregados anteriormente | X6100 |
| X6200 | Oficial 0.3.14 exacta | X6200 |

Ambas pantallas usan la geometría 800 × 480 definida por OpenX6X00. Cada compilación
conserva su backend de hardware y los componentes RADE de la base. El ayudante Python
es compartido. El instalador comprueba modelo, versión, hashes y dependencias antes de
aplicar. Si la base de Joan difiere, se detiene: no fuerces la instalación.

No cambia kernel, bootloader, firmware base, biblioteca de control ni imagen de tarjeta.
Reemplaza tres archivos: GUI, ayudante Kiwi y versión, mediante el actualizador original.

## Instalación

Descomprime el ZIP de TU MODELO y copia install_partial.py junto con el paquete
.tar.gz a /mnt/kiwi de esa radio. Usa este instalador actualizado.

Comprobar primero (sustituye MODELO por x6100 o x6200 según corresponda):

```sh
cd /mnt/kiwi
python3 install_partial.py OpenX6X00-MODELO-v0.3.14-kiwi4.1-update.tar.gz
```

Sólo si aparece Preflight OK:

```sh
python3 install_partial.py OpenX6X00-MODELO-v0.3.14-kiwi4.1-update.tar.gz --install
```

El paquete personal no tiene firma oficial. El instalador crea temporalmente la excepción
para paquetes sin firma y la retira al terminar si la creó él; un corte puede interrumpir
la limpieza. No sustituye la clave pública ni el actualizador original.

Para volver a la instalación inmediatamente anterior:

```sh
/usr/sbin/x6100-update rollback
```

El programa conserva este nombre también en X6200. Sólo hay un respaldo inmediato;
conserva una copia de la microSD si necesitas una recuperación completa.

## Verificado aquí

- Compilaciones ARM hard-float separadas, con HW_BACKEND=x6100 y HW_BACKEND=x6200.
- Biblioteca de control correcta para cada modelo, sin enlazar la del otro modelo.
- Cargador y símbolos contrastados contra cada imagen oficial 0.3.14: 42 bibliotecas,
  sin símbolos obligatorios ausentes ni rutas de construcción en RPATH/RUNPATH.
- 40 pruebas offline; subprocesos del ayudante repetidos con el Python ARM de cada
  imagen bajo QEMU. Incluye servidor simulado que no entrega audio/cascada hasta recibir
  indicativo y contraseña correctos, con espacios y símbolos.
- Puerta de recepción, dial privado, límites de frecuencia, bloqueo mientras se escribe
  y geometría comprobados compilando los handlers de producción con ambas configuraciones.
- Gestor de audio: 136 comprobaciones correctas con cada configuración de placa.
- Backend X6200: 127 comprobaciones correctas con I2C/base simulados y biblioteca v0.1.1.
- Paquetes reales: preflight, staging con el actualizador original y restauración byte a byte
  sobre la base oficial de ambos modelos y sobre la entrega KiwiSDR4 anterior de X6100.
- Rechazo de paquetes del otro modelo tanto en el instalador como en el actualizador original.

## Pendiente en las radios físicas

Estos controles verifican compilación, protocolo, dependencias e instalación. No son una
prueba física ni permiten garantizar todavía el funcionamiento completo de ambos equipos.

En tu X6100 y en la X6200 de Joan hay que confirmar:

1. Arranca la GUI y se abre APP > KiwiSDR.
2. Receptor público sin clave: audio y cascada.
3. KiwiSDR privado de Joan con indicativo y contraseña: conexión y audio/cascada.
4. Clave incorrecta: error visible; clave correcta: permite reintentar.
5. Dial sólo sintoniza el receptor remoto, VOL cambia el volumen, teclado y menús responden.
6. Salir devuelve el audio a la radio; si la radio transmite, la sesión Kiwi se interrumpe.
7. Clear key y cambiar receptor eliminan la clave de la sesión.

No se ha instalado remotamente en ninguna radio ni contactado con Joan.

## Fuentes y construcción

Los fuentes completos se entregan por separado. Se incluye un parche incremental contra
KiwiSDR4. Se requiere un SDK ARM compatible con la imagen y la biblioteca de control y
cabeceras del modelo elegido. Para el script de construcción:

```sh
MODEL=x6100 tools/kiwi/build_partial.sh /ruta/SDK/host /ruta/oficial-x6100-update.tar.gz /ruta/salida-x6100
MODEL=x6200 tools/kiwi/build_partial.sh /ruta/SDK/host /ruta/oficial-x6200-update.tar.gz /ruta/salida-x6200
```

La firma y el modelo de la base oficial se verifican al generar el paquete. El generador
rechaza un ELF cuyo identificador o biblioteca de control corresponda al otro modelo.
Los registros en comprobaciones describen las verificaciones, no una aceptación física.
