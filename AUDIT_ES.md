# Revisión de código y alcance de verificación

## Problemas corregidos

| Componente | Problema previo | Corrección |
|---|---|---|
| RG | Declaraba no limitación al comparar dos marcados alcanzables cualesquiera. | Exige cobertura estricta de un ancestro de la ruta de disparos y monotonía; desactiva el atajo con inhibidores o conjuntos de conflicto. |
| SCC | Exigía todos los labels en todas las SCC. | Comprueba las SCC terminales, condición necesaria y suficiente para el RG finito. |
| SCC | Tarjan recursivo podía superar la profundidad de recursión. | Kosaraju iterativo. |
| Menús | Bloquear las señales de QAction impedía actualizar correctamente el estado interno de QActionGroup. | Mantener exclusividad y permitir changed; setChecked no genera triggered. También se corrige el menú de breakpoints. |
| T-time | Rechazaba el intervalo válido [a,a]. | Acepta igualdad. |
| Simulación gráfica | Si el reloj avanzaba a un breakpoint sin disparo, se mostraba deadlock y podían quedar congelados colores antiguos. | Actualiza marcado/colores y distingue breakpoint de deadlock. |
| Arcos | Los umbrales de arcos reading e inhibitor paralelos se sumaban, aunque son pruebas independientes. | Máximo para reading y mínimo para inhibitor. Los arcos ordinarios siguen sumándose. |
| Reducciones | Podían eliminar dependencias de arcos extendidos o conjuntos de conflicto. | Restricción explícita a redes ordinarias sin conjuntos de conflicto. Se mantienen los requisitos unitarios de la construcción y se fusionan arcos paralelos ordinarios de RA1. |
| RC2 y RA2 | Se podían interpretar como garantías de propiedades no justificadas para toda red. | RC2 advierte que quitar una transición puede ocultar su falta de vivacidad; RA2 con pre-disparos advierte del cambio de M0. No se altera la regla estructural solicitada. |
| Modelo y archivos | Validación incompleta de parámetros no finitos, referencias de arcos y conjuntos de conflicto inválidos; estos últimos se descartaban silenciosamente. | Validación y error explícito; se evita modificación parcial al editar propiedades inválidas. |
| GUI | Métodos duplicados `mark_dirty`, `update_window_title`; cancelación de propiedades marcaba como sucio; Save As fallido cambiaba la ruta. | Eliminadas duplicidades, cambios solo al confirmar y restauración de ruta en caso de fallo. |

## Pruebas realizadas

- Compilación sintáctica de todos los módulos Python.
- Pruebas de regresión del núcleo: simulación de los cuatro tipos anteriores, estadísticas, congelación de marcas, breakpoints, prioridad, semilla, seis reducciones, RG, SCC de 2500 nodos, PDF Graphviz, parser lógico, persistencia PNML/JSON y exportación ST.
- Artículo: ecuación (1), TEL: los cuatro P-semiflujos de la Tabla 1 y los tres T-semiflujos de las secuencias de la sección 3.1/3.2. Figura 3: los dos generadores de soporte mínimo sobre Q_+; el tercer vector no es un generador mínimo de soporte.
- Comprobación adicional del algoritmo por enumeración independiente de soportes pequeños (véase registro de pruebas si disponible).

## Limitaciones

No se ha podido ejecutar Qt (PySide6 no instalado, intento de instalación sin distribución disponible) ni compilar el ST con un compilador de PLC. Las pruebas gráficas opcionales se incluyen para ejecutarlas localmente. El editor, las interacciones con el ratón, los diálogos de Design y la importación de ST en un autómata deben comprobarse en el equipo de destino. La compilación Python no garantiza ausencia de errores en ejecución.

No se ha cambiado la semántica estocástica preexistente de resolución de conflictos antes de la carrera temporal; la simulación T-time selecciona un instante dentro del intervalo, no enumera clases de estados. Las reglas de reducción requieren sus hipótesis clásicas y el resultado de una reducción no es una prueba universal para la red original cuando se modifica M0 o se elimina una transición potencialmente muerta. La simulación interpretada BOOL se ha añadido posteriormente; entradas numéricas, flancos, acciones memorizadas y una política alternativa de planificación de transiciones PLC quedan como extensiones posteriores.

## Actualización: vector de marcado ST y simulación interpretada

Se utiliza un plan de transición común para generación de ST y emulación de scan. Se verifica el guard lógico, los umbrales de arcos ordinarios y de lectura, los inhibidores y el rango LINT antes de aplicar el incremento vectorial. El simulador mantiene el marcado por separado, sin alterar el modelo. Las pruebas nuevas cubren Start/Stop, guards verdaderos sin marcado suficiente, arcos ponderados/reading/inhibitor, un disparo por scan, conflictos resueltos por orden de ID, salidas OR, self-loops, desbordamiento y reset. Se incluyen dos pruebas Qt opcionales. En esta revisión pasaron 44 pruebas del núcleo; las dos de Qt fueron omitidas por falta de PySide6. No se compiló el ST en un IDE de PLC.

### Actualización INT
Se sustituye LINT por INT exclusivamente en el generador ST y su emulador de scan. Se eliminan las condiciones de capacidad de disparo por petición del usuario. Se mantienen las validaciones de representabilidad de pesos y marcado inicial; el simulador usa enteros Python y el PLC requiere marcados alcanzables representables por INT.
