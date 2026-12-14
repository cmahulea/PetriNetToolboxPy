# PetriNetToolboxPy — actualización de noviembre de 2026

Base: `PetriNetToolboxPy_current_RG_SCC_properties.zip`. Se conservan el editor, las cuatro clases anteriores, la simulación, los arcos Bézier, el diseño paramétrico y las seis reglas de reducción.

## Instalación

Python 3.10+; en el entorno virtual del proyecto:

```bash
python -m pip install -r requirements.txt
python main.py
```

Para los PDF del grafo se necesita también Graphviz (`dot` disponible en PATH). No se añaden dependencias Python.

## Semiflujos P y T

En modo Draw: **Analysis → P-semiflows** o **T-semiflows**. Se muestra el orden de los lugares o transiciones, los vectores, los elementos cubiertos/no cubiertos y, para P, las ecuaciones de conservación y cotas de marcado derivadas. `Save report...` guarda el informe en TXT.

El algoritmo sigue el Algoritmo 3 de G. Memmi, K. Barkaoui, Z. Ma y C. Mahulea, *Structural analysis of Petri nets*, pp. 24–25. Para P se inicializa A=C y D=I; para T se usa A=C^T. Para eliminar una columna se combinan las filas de signos opuestos con coeficientes positivos enteros, se eliminan las filas con entrada no nula y se divide la fila nueva de A y D por el MCD de D. Se mantiene A=D·C (o D·C^T) y se quitan duplicados y soportes estrictamente no mínimos. El resultado son generadores primitivos de soporte mínimo sobre Q_+, no una base de Hilbert sobre N. Aritmética entera exacta. Para redes grandes hay límites de filas, memoria densa y combinaciones; si se exceden se notifica sin presentar un resultado incompleto como completo. El cálculo es síncrono; redes grandes pueden tardar.

Los arcos reading e inhibitor no cambian el marcado y no aportan incidencia. Los semiflujos se calculan sobre la estructura subyacente en cualquier tipo de red. No garantizan la ejecutabilidad de una secuencia ni la vivacidad. Las cotas P se obtienen de f^T M0/f[p] y no son necesariamente exactas.

## Red de Petri interpretada

1. `Modeling → Petri Net Type → Interpreted PN` (nuevo tipo mutuamente excluyente, sin temporización).
2. `Interpretation → Input and output variables...`: una variable por línea, todas BOOL, nombres IEC válidos y sin colisiones por mayúsculas/minúsculas. Se reserva el prefijo `PN_`.
3. Doble clic en una transición: `Guard (BOOL)`; p.ej. `Start AND NOT Stop`. Operadores `NOT`, `AND`, `XOR`, `OR`, paréntesis, `TRUE` y `FALSE`. Un guard vacío equivale a TRUE. Solo se permiten variables de entrada en las expresiones; no se ejecuta código arbitrario.
4. Doble clic en un lugar: `Output functions`; una asignación por línea, p.ej. `Motor` (equivale a `Motor := TRUE`) o `Lamp := NOT Stop`. Un lugar activo es aquel cuyo marcado es mayor que cero. Cada salida se calcula como el OR de las contribuciones de todos los lugares activos, y es FALSE cuando no hay contribución verdadera. Se trata de salidas continuas, no de acciones memorizadas Set/Reset. Las expresiones aparecen junto a los nombres de nodos y en sus tooltips.
5. `File → Save As...` guarda el PNML/XML completo: variables, guards, funciones de salida, topología, marcado inicial, tipo de red y curvas. Al reabrir se recupera toda la información. Los modelos antiguos conservan su compatibilidad con los nuevos campos opcionales.
6. `Interpretation → Generate Structured Text (ST)...`: vista previa con selector de dialecto (**Siemens TIA Portal**, fuente SCL `.scl`, por defecto; o **IEC 61131-3**, `.st`) y `Save...`.

### Semántica ST (actualizada en noviembre de 2026 para seguir la H19)

Cada llamada al bloque es un ciclo del PLC y sigue el método de la H19, «Redes de Petri en ST»:

1. `PN_Libre := PN_M`. Son las marcas del inicio del ciclo que aún no ha reservado nadie.
2. Hay **una transición, un IF**, en orden natural de identificador (t1, t2, …, t10). Una transición dispara si su condición es TRUE y `PN_Libre` cubre Pre. Los arcos de lectura se comprueban también en `PN_Libre` y los inhibidores en `PN_M`. Al disparar, la transición reserva Pre en `PN_Libre`, suma -Pre+Post a `PN_M` y pone `PN_Disp[j] := TRUE`.
3. En un mismo ciclo pueden disparar varias transiciones que no estén en conflicto. Si hay conflicto, gana la que va antes en el orden. Una marca creada en el ciclo espera al ciclo siguiente. Las transiciones disparadas en un ciclo, tomadas en el orden del bucle, forman siempre una secuencia de disparo de la red, así que el PLC solo visita marcados alcanzables.
4. Las salidas de Moore se calculan desde el marcado nuevo.
5. `PN_Reset` (entrada siempre presente): mientras está a TRUE no se dispara nada y el marcado se carga con m0; la imagen de salidas de reinicio de la planta se aplica fuera del bloque.
6. `PN_Fallo` vigila los P-invariantes, que son los P-semiflujos de soporte mínimo, y comprueba que no haya marcas negativas.

**Dialecto TIA Portal.** Genera solo el `FUNCTION_BLOCK "PN_Controller"`, con la sintaxis de fuente externa: `{ S7_Optimized_Access := 'TRUE' }`, `BEGIN` y variables locales con `#`. Al final incluye, comentado, un ejemplo de llamada desde el OB1 con el DB de instancia `"PN_Controller_DB"`. Para usarlo: `External source files → Generate blocks from source`.

**Dialecto IEC.** Genera el bloque y un `PROGRAM PN_Main` de ejemplo, como antes.

**Salidas del bloque.** Además de las salidas del usuario:
- `PN_M`: el marcado, con el índice de cada lugar documentado;
- `PN_Disp`: qué transiciones dispararon en el ciclo;
- `PN_Fallo`.

**Flancos y temporizadores.** Las condiciones son entradas BOOL. Los flancos (R_TRIG) y los temporizadores (TON) se calculan fuera del bloque y se pasan como entradas. Por ejemplo, `T_M(IN := PN_M[6] > 0 AND NOT PN_Disp[5])`, como en la H19.

**Ejemplos.**
- `examples/Celula_H19.xml`: la red de la célula de la H19, con sus `.scl` y `.st`.
- `examples/StartStop.xml`, con sus `.scl` y `.st`.

**Limitaciones.**
- No se ha compilado en TIA Portal ni probado en un PLC real.
- No es un controlador de seguridad certificado.
- Se rechazan los conjuntos explícitos de resolución de conflictos.
- No hay control de capacidad: los marcados alcanzables deben caber en INT (0..32767).

### Simulación interactiva de redes interpretadas

Seleccionar `Interpreted PN` y pulsar **Interactive Simulation** en la barra de herramientas o `Interpretation → Interactive simulation...`. La ventana modal permite observar el marcado y la transición disparada en el editor sin editar el modelo durante el experimento.

- Las entradas BOOL son casillas editables, inicialmente FALSE. Las salidas son indicadores de solo lectura (TRUE/1 o FALSE/0), calculados a partir de las funciones de salida de los lugares marcados y de las entradas actuales.
- Por defecto se ejecutan scans automáticos cada 500 ms (intervalo de visualización ajustable). Al cambiar una entrada se ejecuta inmediatamente un scan y se reinicia el intervalo. Cada scan es un ciclo como el del ST: reserva de marcas del inicio del ciclo, varias transiciones por ciclo y el mismo orden. Mantener una entrada TRUE permite disparos sucesivos cuando el marcado lo permite. Este intervalo no es tiempo de simulación de la red.
- Desactivar `Automatic scans` permite modificar varias entradas sin disparar transiciones; `Step (one scan)` ejecuta un scan. En pausa se siguen visualizando las funciones de salida con las entradas actuales.
- `Reset` pausa la simulación, restaura M0 y pone las entradas a FALSE. La ventana muestra el número de scans, disparos y las transiciones disparadas en el último scan (resaltadas en el editor). Cerrar detiene el temporizador y restaura la visualización inicial; el marcado guardado y el modelo no se modifican.
- Se rechazan los conjuntos explícitos de resolución de conflictos, igual que en ST. No se incluyen flancos ni temporizadores PLC. La simulación no equivale a una ejecución validada en un PLC real.

Ejemplos: `examples/StartStop.xml` (dos lugares, Start/Stop) y `examples/Celula_H19.xml` (célula de la H19), con sus exportaciones `.scl` (TIA) y `.st` (IEC).

## Reducciones con pesos y traslado de propiedades

- Las reglas RA1, RB1, RB2 y RC1 aceptan arcos con pesos, en las condiciones de la H17. RA2 y RC2 siguen exigiendo peso 1 en su construcción.
- Tras aplicar reducciones, **Analysis → Liveness and reversibility** dice qué propiedades se trasladan a la red original y por qué (véase `CAMBIOS_AUDITORIA_2026-11.md`).
- Para el grafo de una red interpretada: Modeling → Petri Net Type → Untimed PN; después se vuelve a Interpreted PN para generar el ST. Las guardas y las salidas se conservan.

## Pruebas

```bash
python -m unittest discover -s tests -v
```

Las pruebas del núcleo no necesitan PySide6 (excepto las pruebas gráficas opcionales). Véase `AUDIT_ES.md`.

### Actualización del tipo de marcado ST
El vector PN_M utiliza INT (16 bits con signo), con literales enteros sin prefijo. La exportación y el simulador interpretado no añaden condiciones de capacidad al disparo. El simulador usa enteros Python sin límite de 16 bits; el ST usa INT y requiere que los marcados alcanzables no superen 32767. Se rechazan marcados iniciales y pesos individuales o agregados fuera del rango. Los demás tipos de red no cambian.
