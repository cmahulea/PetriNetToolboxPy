# Cambios de la auditoría de noviembre de 2026 (versión 3)

Revisión para la asignatura Automatización Industrial (EINA-Unizar, 2026-27).

- **Informe completo:** `Auditoria_PetriNetToolboxPy_2026-11_v2.docx`.
- **Parche respecto al zip original:** `PetriNetToolboxPy_auditoria_2026-11_v2.patch`.

## 1. Generación de ST como en la H19 (`interpreted.py`, `interpretationMenu.py`, `interpretedSimulationDialog.py`)

- **Ciclo del PLC.** Funciona así:
  - `PN_Libre := PN_M` al inicio del ciclo.
  - Hay un IF por transición, en orden natural (t1, t2, …, t10).
  - Una transición dispara si su condición es TRUE y `PN_Libre` cubre Pre. Al disparar, reserva Pre en `PN_Libre` y suma -Pre+Post a `PN_M`.
  - Pueden disparar varias transiciones por ciclo. Las marcas nuevas esperan al ciclo siguiente.
  - Las salidas de Moore se calculan desde el marcado nuevo.
- **Reinicio.** Entrada `PN_Reset`: mientras está activa se inhiben los disparos y se carga m0 (requisito del T3). El simulador lo emula con `scan(reset=True)`.
- **Vigilancia.** `PN_Fallo` comprueba los P-invariantes (los P-semiflujos de soporte mínimo) y que no haya marcas negativas. `PN_Disp` indica las transiciones disparadas en el ciclo, para los temporizadores.
- **Dialectos.**
  - **TIA Portal:** fuente SCL `.scl`. Genera solo el FB, con un ejemplo de llamada desde el OB1. Es el dialecto por defecto.
  - **IEC 61131-3:** `.st`, con un `PROGRAM` de ejemplo.
- **Simulador interactivo.** Usa exactamente la misma semántica y resalta todas las transiciones disparadas en el ciclo. `scan()` devuelve ahora una tupla.
- **Semántica anterior.** Disparaba una sola transición por ciclo (IF/ELSIF). Se ha sustituido.
- **Ejemplo nuevo.** `examples/Celula_H19.xml` es la célula de la H19, con su `.scl` y su `.st`. Se ha regenerado `StartStop.st` y se ha añadido `StartStop.scl`.

## 2. Orden natural de lugares y transiciones (`petriNet.sorted_ids`)

Antes se ordenaba lexicográficamente: p1, p10, p11, p2… Ahora se ordena p1, p2, …, p10 en:
- los vectores de marcado del grafo;
- los semiflujos;
- el ST;
- los registros de simulación;
- las listas de la GUI.

## 3. Traslado de propiedades tras una reducción (`reduction.py`, `reachabilityAnalysis.transfer_report`)

Cada regla aplicada queda anotada en `net.reduction_notes`. Las notas se borran con cualquier edición manual. El informe **Analysis → Liveness and reversibility** añade un apartado «Transfer to the original net» con el veredicto (acotada, viva, reversible) de la **red original**:

- **RA1, reversibilidad.** Si •q = {t}, la red original es reversible si y solo si se cumplen las dos condiciones:
  - la red reducida es reversible;
  - alguna transición de salida de q dispara en el grafo reducido (q se puede vaciar), o p no se marca nunca.

  Si •q ≠ {t}, la reversibilidad no se traslada.
- **RA1, vivacidad.** Si p no tiene transiciones de entrada, la red original **no** es viva (t dispara como mucho M0(p) veces).
- **RA2, acotación.** La acotación se traslada si un P-semiflujo cubre el lugar eliminado. Con predisparo (M0(p) > 0), la reversibilidad no se traslada.
- **RC2 generalizada.** La vivacidad no se traslada.
- **Transición de la condición de RA1 eliminada después (versión 3).** Si una reducción posterior elimina una transición que interviene en la condición de una RA1 anterior, se comprueba si esa transición puede dispararse en la red en el momento de eliminarla. Se hace con el grafo de alcanzabilidad, con un límite de 50 000 marcados. Las reducciones intermedias conservan la disparabilidad de las transiciones que quedan.
  - Si dispara, la condición se cumple.
  - Si no dispara nunca, se descarta.
  - Si el grafo no es finito o es demasiado grande, el veredicto queda «no se puede concluir». Nunca se concluye «NO reversible» a partir de una condición solo suficiente.
  - Si una RA1 posterior elimina la transición, sus salidas sirven de condición suficiente.
  - Antes, cualquier eliminación dejaba la reversibilidad sin concluir. Era el caso de los enunciados T2-03, T2-09 y T2-10.

## 3 bis. Reglas con pesos (versión 3, `reduction.py`)

Las reglas aceptan ahora los pesos que admite la H17:

- **RA1:** los arcos internos p→t→q tienen peso 1; los arcos externos del lugar fusionado pueden tener cualquier peso.
- **RB1:** dos lugares con filas Pre y Post idénticas, pesos incluidos.
- **RB2:** dos transiciones con columnas Pre y Post idénticas, pesos incluidos.
- **RC1:** bucles equilibrados (Pre[p,t] = Post[p,t]) con M0(p) ≥ máx Pre[p,t].

Antes solo se aceptaban arcos de peso 1. Por eso la herramienta no encontraba pasos de reducción de los enunciados T2-03 y T2-10.

Verificación: los mismos pasos de reducción de los 10 enunciados del T2 se aplican en la herramienta, y el informe de traslado coincide con las propiedades de la red controlada. Además se han generado al azar unas 10 000 redes con pesos 1–3 y de 1 a 4 reducciones: ninguna conclusión es errónea.

## 4. Primera versión de la auditoría (se mantiene)

- Indicadores `preserves_liveness` (RC2) y `preserves_reversibility` (RA2), con avisos en la GUI.
- Limpieza de pyflakes.
- `requirements.txt` declara Python >= 3.10 y Graphviz.

## Pruebas

- Pruebas unitarias en total: 74, todas OK. Antes de la auditoría había 51. Las 6 nuevas de la versión 3 están en `test_audit_2026.py` (clases `WeightedRules` y `DrainRemovedLater`).
- Ficheros nuevos de pruebas:
  - `tests/test_audit_2026.py`: reducciones y traslado de propiedades;
  - `tests/test_h19_st.py`: semántica H19, ejemplo de la célula y orden natural.
- Las pruebas de `tests/test_core.py` sobre la red interpretada se han adaptado a la nueva semántica.
