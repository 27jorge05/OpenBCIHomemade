# Cómo hicimos compatible el dongle virtual con OpenBCI GUI

Esta guía explica el sistema completo y el razonamiento utilizado para integrar
el simulador `virtual-cyton-dongle` con OpenBCI GUI 5.2.2 en Linux.

No se está emulando físicamente un dispositivo USB. Se combinan un
pseudo-terminal de Linux, el protocolo binario Cyton, un nombre serial estable y
una pequeña modificación de OpenBCI GUI.

## 1. Arquitectura final

```text
VirtualCyton (Python)
        |
        | extremo master del PTY
        v
 /dev/pts/N                     puerto temporal real
        ^
        |
 /tmp/virtual-cyton-1000        enlace actualizado por el simulador
        ^
        |
 /dev/ttyUSB99                  nombre estable visible para la GUI
        ^
        |
 OpenBCI GUI modificada
        |
        v
 BrainFlow CYTON/CYTON_DAISY    abre el serial y decodifica los paquetes
```

Cada capa resuelve un problema diferente:

1. El PTY permite que dos programas se comuniquen como si hubiera un cable
   serial.
2. El simulador implementa comandos y paquetes Cyton.
3. Los enlaces mantienen un nombre estable aunque cambie `/dev/pts/N`.
4. La modificación de OpenBCI GUI permite seleccionar un puerto sin identidad
   USB FTDI.
5. BrainFlow recibe y decodifica las muestras.

## 2. Master y slave del pseudo-terminal

Python crea el pseudo-terminal con:

```python
self.master_fd, self.slave_fd = pty.openpty()
```

Los dos descriptores representan extremos del mismo canal:

```text
simulador                     aplicación lectora
  master  <-------------------->  slave
                                  /dev/pts/N
```

El simulador lee desde `master` los comandos enviados por la aplicación. Cuando
escribe paquetes en `master`, la aplicación los recibe abriendo `/dev/pts/N`.

La palabra *slave* no significa otra placa ni otro controlador. Es únicamente el
extremo público del pseudo-terminal.

## 3. El paquete Cyton de 33 bytes

Cada paquete mantiene el formato de Cyton:

```text
┌────────┬──────────┬─────────────────────┬──────────────┬────────┐
│ 0xA0   │ contador │ 8 canales × 3 bytes │     AUX      │ 0xCX   │
│ 1 byte │ 1 byte   │      24 bytes       │   6 bytes    │ 1 byte │
└────────┴──────────┴─────────────────────┴──────────────┴────────┘
                          Total: 33 bytes
```

- `0xA0` marca el comienzo. No es una dirección.
- El contador permite ordenar paquetes y detectar pérdidas. Va de 0 a 255 y
  vuelve a 0.
- Cada canal es un entero signed-24 big-endian.
- Los seis bytes AUX se interpretan según el byte final.
- `0xC0` indica paquete estándar con acelerómetro.
- Otros finales, como `0xC1` a `0xC6`, cambian el significado de AUX.

El simulador actual usa `0xC0` y envía un acelerómetro fijo `(0, 0, 1000)`.

## 4. Cómo funciona Daisy

Un paquete Cyton solo tiene espacio para ocho canales. Daisy no agranda el
paquete; alterna dos bancos:

```text
contador impar -> CH1-CH8
contador par   -> CH9-CH16
```

Ejemplo:

```text
paquete 1 -> CH1-CH8, muestra lógica 0
paquete 2 -> CH9-CH16, muestra lógica 0
paquete 3 -> CH1-CH8, muestra lógica 1
paquete 4 -> CH9-CH16, muestra lógica 1
```

El transporte conserva 250 paquetes por segundo. Cada banco aparece en la mitad
de ellos, así que cada uno de los 16 canales tiene 125 muestras por segundo.

El modo se selecciona al iniciar:

```bash
python3 -m virtual_cyton.simulator --board cyton
python3 -m virtual_cyton.simulator --board daisy
```

## 5. Comandos implementados

El simulador acepta comandos desde el serial y desde su terminal:

| Comando | Acción |
|---------|--------|
| `b` | Iniciar streaming |
| `s` | Detener streaming |
| `v` | Reinicio lógico y respuesta terminada en `$$$` |
| `?` | Información básica de la placa virtual |

OpenBCI GUI y BrainFlow envían los comandos seriales automáticamente. Al usar la
GUI no hace falta escribir `b` en la terminal.

## 6. Por qué apareció `BlockingIOError`

El master se configura como no bloqueante. Si el simulador transmitía sin que
ningún programa leyera el slave, el búfer del kernel terminaba lleno:

```text
BlockingIOError: [Errno 11] Resource temporarily unavailable
```

Esto no significaba que el paquete fuera incorrecto. Significaba que el
productor generaba datos más rápido de lo que eran consumidos: no había
consumidor.

Se agregó `write_to_port()`. Ahora `EAGAIN` y `EIO` se consideran condiciones
temporales: la muestra se descarta y el simulador continúa vivo.

## 7. Por qué `/dev/pts/N` no aparecía en OpenBCI GUI

La GUI 5.2.2 no muestra todos los puertos seriales. Su método
`getCytonComPorts()` enumera puertos con `jSerialComm` y después acepta solamente
descripciones que comiencen con:

```java
{"FT231X USB UART", "VCP"}
```

Un dongle real contiene un conversor USB/serial FTDI y proporciona esa identidad.
Un pseudo-terminal no posee fabricante, VID, PID ni descriptor USB. Por eso
crear paquetes Cyton correctos no bastaba para aparecer en la lista.

## 8. El puente `/dev/ttyUSB99`

Se creó una vez este enlace con permisos administrativos:

```bash
sudo ln -s /tmp/virtual-cyton-1000 /dev/ttyUSB99
```

Significado:

- `sudo`: permite escribir dentro de `/dev`.
- `ln`: crea un enlace.
- `-s`: el enlace es simbólico, parecido a un acceso directo.
- Primer camino: destino.
- Segundo camino: nombre nuevo.

No se copia ningún dispositivo. `/dev/ttyUSB99` redirige las operaciones.

El simulador crea o actualiza el segundo enlace al usar:

```bash
python3 -m virtual_cyton.simulator --board daisy --gui-compatible
```

Si el PTY nuevo es `/dev/pts/17`, queda:

```text
/dev/ttyUSB99 -> /tmp/virtual-cyton-1000 -> /dev/pts/17
```

Puede comprobarse con:

```bash
readlink -e /dev/ttyUSB99
```

## 9. Modificación de OpenBCI GUI

El código oficial 5.2.2 está en el proyecto vecino:

```text
../openbci-gui-virtual-port
```

Se modificó `OpenBCI_GUI/ControlPanel.pde` para agregar siempre en Linux:

```java
final String virtualCytonPort = "/dev/ttyUSB99";
if (isLinux()) {
    results.add(virtualCytonPort);
}
```

Esto corrige la enumeración, pero apareció un segundo problema.

## 10. Por qué fallaba Auto-Connect después de aparecer el puerto

El Auto-Connect original supone que todo puerto Cyton representa un dongle
físico. Antes de iniciar BrainFlow intenta consultar el canal del radio y, si
falla, escanea todos los canales RF.

El dongle virtual no tiene radio. Su transporte ya es local, por lo que un canal
RF no tiene sentido. El resultado era:

```text
CytonAutoConnect: Error reading from Serial/COM port
Found a Cyton dongle, but could not connect to the board...
```

La solución no fue inventar un radio innecesario. Para `/dev/ttyUSB99` se omite
exclusivamente el escaneo RF y se llama directamente a la inicialización:

```java
if (openBCI_portName.equals("/dev/ttyUSB99")) {
    println("CytonAutoConnect: Virtual dongle selected; skipping physical RF scan.");
    controlPanel.initBox.initButtonPressed();
    return;
}
```

Los dongles físicos conservan el comportamiento original.

## 11. Papel de BrainFlow

OpenBCI GUI delega la comunicación con la placa a BrainFlow. Se probó el
simulador directamente con `CYTON_DAISY_BOARD` antes de modificar la GUI.

La prueba oficial realizó:

```text
prepare_session()
start_stream()
lectura de matriz de 32 filas
stop_stream()
release_session()
```

BrainFlow abrió el PTY, envió `v`, `d`, `b` y recibió aproximadamente 124
muestras Daisy durante un segundo. Esto demostró que el formato serial era
compatible y que el primer bloqueo estaba en la interfaz de selección, no en los
33 bytes.

Esta separación fue esencial para depurar correctamente:

```text
¿BrainFlow lee el puerto explícito?
    no  -> problema de protocolo, comandos o PTY
    sí  -> problema de enumeración/inicialización de la GUI
```

## 12. Ejecución completa

### Preparación única

```bash
sudo ln -s /tmp/virtual-cyton-1000 /dev/ttyUSB99
```

Si informa `File exists`, ya fue creado y no debe repetirse.

### Terminal del simulador

Para Daisy:

```bash
cd /home/luis/Documents/neurotech/OpenBCIHomemade/virtual-cyton-dongle
python3 -m virtual_cyton.simulator --board daisy --gui-compatible
```

Para Cyton de ocho canales:

```bash
python3 -m virtual_cyton.simulator --board cyton --gui-compatible
```

### GUI modificada

```bash
cd /home/luis/Documents/neurotech/OpenBCIHomemade/openbci-gui-virtual-port
./run-openbci-virtual.sh
```

En la interfaz:

```text
Cyton Live
-> 8 Channels o 16 Channels/Daisy
-> Serial
-> Manual
-> Refresh List
-> /dev/ttyUSB99
-> Auto-Connect / Start Session
```

## 13. Mensajes esperados

Al abrir la variante correcta:

```text
=== OpenBCI GUI MODIFICADA: puerto virtual /dev/ttyUSB99 habilitado ===
```

Al refrescar:

```text
ControlPanel: Found virtual Cyton Dongle on COM port: /dev/ttyUSB99
```

Al conectar:

```text
CytonAutoConnect: Virtual dongle selected; skipping physical RF scan.
```

Si falta la primera frase, se abrió la GUI original. Si aparece la primera pero
no la segunda, no se refrescó la lista. Si aparecen ambas pero falla después, el
problema está en la apertura o inicialización serial.

## 14. Diagnóstico por capas

### Verificar el simulador sin GUI

```bash
python3 demo_reader.py --daisy /dev/pts/N
```

`N` debe reemplazarse por el número real mostrado por el simulador.

### Verificar el enlace estable

```bash
ls -l /dev/ttyUSB99
readlink -e /dev/ttyUSB99
```

### Verificar que no haya dos consumidores

El demo y la GUI no deben leer simultáneamente el mismo PTY. Los bytes se
repartirían entre procesos y ambos recibirían paquetes incompletos.

### No ejecutar la GUI como root

El mensaje genérico sobre acceso de administrador no obliga a usar `sudo`. El
PTY pertenece al usuario que ejecuta el simulador. Ejecutar una GUI completa como
root crea riesgos y archivos de configuración con propietario incorrecto.

## 15. Pruebas automatizadas

Desde la carpeta del simulador:

```bash
python3 -m unittest discover -v
```

Las pruebas cubren:

- Codificación y decodificación de signed-24.
- Tamaño y estructura de paquete.
- Inicio mediante `b`.
- Alternancia de bancos Daisy.
- Inicio Daisy con el banco CH1-CH8.
- Búfer serial lleno sin caída del proceso.

## 16. Qué se emula y qué no

Sí se emula:

- Serial bidireccional.
- Paquetes binarios Cyton de 33 bytes.
- Ocho canales a 250 Hz.
- Dieciséis canales Daisy intercalados a 125 Hz.
- Contador de muestra.
- Datos AUX tipo `0xC0`.
- Comandos mínimos usados por BrainFlow.

No se emula todavía:

- Un dispositivo USB físico con VID/PID FTDI.
- Radio RFDuino/Gazelle.
- Canales RF reales.
- Todos los comandos del firmware Cyton.
- Registros completos del ADS1299.
- Acelerómetro físico.
- Todos los tipos AUX `0xC1` a `0xCF`.

La compatibilidad se consigue omitiendo en la GUI una comprobación de hardware
que no aplica al transporte virtual; no se finge que existe un radio real.

## 17. Lecciones principales

1. Compatibilidad de datos y detección de hardware son problemas diferentes.
2. Un puerto puede funcionar perfectamente aunque una interfaz lo oculte.
3. Conviene probar primero la capa inferior, BrainFlow, antes de modificar la
   GUI.
4. Los mensajes de error deben ubicarse en la capa que los produce.
5. Un enlace simbólico cambia el nombre visible, pero no añade metadatos USB.
6. Daisy intercala bancos; no aumenta el paquete de 33 bytes.
7. En sistemas no bloqueantes, `EAGAIN` es una condición esperable, no siempre
   un fallo fatal.
8. La mejor solución conserva intacta la ruta de hardware real y añade una ruta
   específica para el entorno virtual.

