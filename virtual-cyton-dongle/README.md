# Dongle virtual OpenBCI Cyton

La explicación completa de la arquitectura, Daisy, el puente serial y la
adaptación de OpenBCI GUI está en
[`OPENBCI_GUI_COMPATIBILITY.md`](OPENBCI_GUI_COMPATIBILITY.md).

Simulador en Python, sin dependencias externas, que crea un puerto serial virtual y
emite señales EEG sintéticas usando paquetes Cyton de 33 bytes. Puede simular una
Cyton de 8 canales a 250 Hz o una Cyton+Daisy de 16 canales a 125 Hz.

El perfil predeterminado `realistic` mezcla ritmos delta, theta, alpha y beta con
ruido multibanda, correlación espacial, deriva, red de 50 Hz, parpadeos, fuga
cardíaca y ráfagas musculares. No es EEG clínico ni sustituye una medición real.

## Interfaz de control

```bash
./run-control.sh
```

Permite elegir Cyton/Daisy, perfil básico/realista, 1–16 salidas independientes,
velocidad y escalas de amplitud, ruido, artefactos, red y frecuencia alfa. Cada
salida aparece como `/tmp/virtual-cyton-UID-N` y recibe paquetes idénticos. La
tabla muestra también el PTY resuelto y métricas de ejecución.

## Ejecutar

Requiere Linux o macOS (usa pseudo-terminales del sistema):

```bash
python3 -m virtual_cyton.simulator --outputs 2
```

La primera linea muestra un puerto parecido a `/dev/pts/5`. En otra terminal:

```bash
python3 demo_reader.py /dev/pts/5
```

El lector envia `b`, recibe 20 muestras y envia `s`. Tambien se puede iniciar el
simulador emitiendo inmediatamente:

```bash
python3 -m virtual_cyton.simulator --autostart
```

Para recuperar las ondas simples originales:

```bash
python3 -m virtual_cyton.simulator --signal-profile basic
```

También puedes escribir `b` seguido de Enter directamente en la terminal del
simulador para iniciar el flujo, y `s` seguido de Enter para detenerlo. Los mismos
comandos siguen disponibles a través del puerto serial para una GUI o un lector.

## OpenBCI GUI oficial en Linux

La GUI puede ocultar los pseudo-terminales `/dev/pts/N`. Después de instalar una
sola vez el puente `/dev/ttyUSB99`, inicia el simulador con:

```bash
python3 -m virtual_cyton.simulator --board daisy --gui-compatible
```

En OpenBCI GUI usa conexión serial Manual, refresca la lista y selecciona
`/dev/ttyUSB99`. El enlace intermedio en `/tmp` se actualiza en cada ejecución,
aunque cambie el número `/dev/pts/N`.

## Modo Daisy

Para emitir 16 canales intercalados:

```bash
python3 -m virtual_cyton.simulator --board daisy
```

Y para reconstruir los dos bancos en el lector de demostración:

```bash
python3 demo_reader.py --daisy /dev/pts/5
```

Los paquetes con contador impar llevan CH1-CH8 y los pares CH9-CH16. El flujo
mantiene 250 paquetes/s; como cada banco aparece en paquetes alternos, cada canal
tiene 125 muestras/s.

## Protocolo implementado

- `b`: iniciar el flujo.
- `s`: detenerlo.
- `v`: reinicio suave y respuesta terminada en `$$$`.
- `?`: informacion basica terminada en `$$$`.
- Paquete: `0xA0`, contador, 8 canales signed-24 big-endian, 3 ejes signed-16 y `0xC0`.

Es una base de desarrollo, no una emulacion completa del firmware ni del radio. El
puerto `/dev/pts/N` es temporal y cambia cada vez que se inicia el simulador.

## Pruebas

```bash
python3 -m unittest discover -v
```
