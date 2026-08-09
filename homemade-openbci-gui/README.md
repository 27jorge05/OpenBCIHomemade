# Homemade OpenBCI GUI

Interfaz en Python para visualizar, procesar y guardar senales EEG provenientes
de una Cyton real o del dongle virtual incluido en el workspace vecino.

Este proyecto se mantendra como un repositorio Git independiente.

## Documentacion del proyecto

Los documentos actuales son:

- `docs/01-requirements.md`: requerimientos del sistema;
- `docs/02-design-options.md`: alternativas de diseño pendientes de aprobación.
- `docs/03-implementation-tasks.md`: veinte tareas trazables e iterativas;
- `docs/04-iteration-evaluations.md`: evaluación de cada iteración.

Despues de aprobar los requerimientos se elaboraran, en orden, el diseno, las
tareas y finalmente el codigo.

## Prueba rapida

Desde la raiz del proyecto:

```bash
python3 main.py
python3 main.py --board daisy
```

La interfaz grafica se inicia con `--gui` cuando PySide6 esta instalado:

```bash
python3 main.py --gui
```

La ventana integra controles para el simulador Cyton hermano, fuente
sintética interna o serial Cyton manual, modos 8/250 y 16/125,
procesamiento, serie temporal, FFT, potencia por bandas y guardado NPZ + JSON.
Selecciona `Virtual Cyton simulator`, elige Cyton o Daisy y pulsa `Turn
simulator on`. La aplicación inicia `../virtual-cyton-dongle` y muestra su
`/dev/pts/N`. Después pulsa `Connect` y `Start`. `Turn simulator off` cierra el
proceso cuando la adquisición está detenida.

La serie temporal crea un panel independiente por canal: 8 para Cyton y 16 para
Daisy. La escala Y es fija y puede elegirse entre ±25, ±50, ±100, ±200, ±500 y
±1000 µV; el valor inicial es ±100 µV.

La validación repetida solicitada se ejecuta con:

```bash
./scripts/validate_20_iterations.sh
```
