# OpenX6X00 0.3.15 + KiwiSDR 4.1.3 (experimental)

Distribución manual de este fork, no oficial de Guru-RF. X6100 y X6200
necesitan sus respectivos paquetes; no intercambiarlos.

En APP > KiwiSDR > Servers mantén pulsado Refresh/Sort para elegir Near me,
SNR (de mayor a menor) o Locator (distancia al locator Maidenhead indicado).
SNR usa la medición general del directorio, no la frecuencia sintonizada.
Cambiar el orden usa el directorio en caché, sin conectarse a receptores.
El ejemplo de la URL manual desaparece al escribir.

Usa el instalador incluido. En /mnt/kiwi, pasa como argumento el archivo
*-update.tar.gz de este ZIP. Primero no añadas opciones: verifica que el
instalador muestre Preflight OK. Solo entonces repite con --install. Las
bases admitidas están comprobadas por modelo y SHA-256; no fuerces el
instalador si rechaza tu base. Solo se acepta la 0.3.15 oficial del mismo modelo, sin modificar.
Los ZIP anteriores para 0.3.14 no sirven en esta base. Conserva una copia de la microSD.
Ejemplo para X6100:

    cd /mnt/kiwi
    python3 install_partial.py OpenX6X00-x6100-v0.3.15-kiwi4.1.3-update.tar.gz
    python3 install_partial.py OpenX6X00-x6100-v0.3.15-kiwi4.1.3-update.tar.gz --install

Para X6200 usa el nombre que contiene x6200. El paquete no lleva firma
oficial. El instalador conserva el actualizador y su origen oficial; el
paquete no incluye kernel, firmware base, bibliotecas ni imagen de tarjeta.

Para volver a la instalación inmediatamente anterior:

    /usr/sbin/x6100-update rollback

Una actualización oficial puede sustituir KiwiSDR. Sigue pendiente la
prueba física en ambos modelos.
