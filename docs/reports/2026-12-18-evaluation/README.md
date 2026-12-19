# Evaluación Independiente de MutantQA: Posición Competitiva, Retorno Técnico y Hoja de Ruta

**Fecha:** 18 de diciembre de 2026  
**Repositorio auditado:** `lilidl-nft/MutantQA` (`main` en `0473a803e3ec859b6d35e9d6555602f11396a16e`, CI 6/6 en verde)  
**Referencias históricas:** `B0` (`338e2b7a`) · `B1` (`0c225981`) · `CURRENT` (`0473a803`)  
**Protocolo y datos locales:** [protocol.md](./protocol.md) · [RESULTS.md](./RESULTS.md)

---

## 1. Resumen Ejecutivo

### Veredicto de posición actual
Tras ejecutar **516 ensayos reproducibles con doble replay en procesos limpios** (396 en `QuixBugs`, 240 en `BugsInPy` desarrollo, 210 en `BugsInPy` proyectos inéditos bajo protocolo anti-filtración y 281 mutantes independientes en `Cosmic Ray`), **MutantQA no es un reemplazo universal de `Hypothesis` ni del muestreo directo**, pero ocupa un **nicho técnico diferenciado y verificable**:

1. **Aceleración confirmada (ADR-011):** El salto de arquitectura en `0473a803` entrega **14,3× de reducción en tiempo de reloj** (`10,65 s → 0,74 s` en `checkout.py`), manteniendo concordancia perfecta **32/32 (100 %)** con `mutmut 3.10.0` sobre los 16 mutantes de AST idéntico.
2. **Superioridad en densidad de prueba y fortaleza ante mutantes ocultos:** Contra un **oráculo independiente de terceros (`Cosmic Ray`, 281 mutantes en 5 objetivos)**, `MutantQA --no-witness-sharing` lideró la tabla global con **94,0 % (264/281)**, superando incluso a `Hypothesis` con 50 ejemplos (**91,8 %**, 258/281) usando **3–4× menos tests**, y superando al muestreo aleatorio del mismo tamaño (`Matched`, **62,3 %**) por **+31,7 puntos porcentuales**.
3. **Contraevidencia crítica (regresión silenciosa de ADR-012):** El modo por defecto actual con *witness sharing* activado (`MutantQA default`) reduce el tamaño de suite de forma agresiva (`9 → 5` en `checkout.py`; `15,5 → 3,0` casos en `QuixBugs`), pero **sacrifica detección de defectos reales**: perdió **7 ensayos reales sobre 81** frente a `--no-witness-sharing` (`50/81 = 61,7 %` vs. `57/81 = 70,4 %`) y cayó **−3,6 pp** en el oráculo oculto de `Cosmic Ray`.
4. **Cuándo gana una alternativa más simple:** Cuando la suite tolera **10 a 50 casos por función** y los defectos no se esconden tras fronteras estrechas, **`Hypothesis` (`62/81` con 10 casos; `71/81` con 50 casos, en `0,03–0,15 s`) y `Random10` (`62/81`, `<0,01 s`) superan a MutantQA en detección bruta de defectos a una fracción del costo de cómputo**.
5. **Cuándo gana MutantQA de forma exclusiva:** En **fronteras estrechas con guía local** (`tqdm #9`: `local_genetic` logra **3/3 = 100 %** en `1,36 s` mientras `Random10` y `Hypothesis 50` fallan **0/3**), en **reglas de negocio donde el 100 % de cobertura de ramas engaña** (`checkout.py`: `92,3 %` vs. `86,8 %` de `Hypothesis 50` con 10× menos tests), y en **algoritmos con particiones o parsers complejos** (`kth`, `httpie #5`, `youtube-dl #27`) cuando se exige una suite compacta, mantenible y revisable por humanos.

> [!IMPORTANT]
> **Resultado decisivo del Track 5 agéntico en vivo (`deepseek-reasoner`, 24 corridas reales):** Con un presupuesto acotado de **10 turnos por tarea**, un agente que solo usa **`pytest` alcanzó 6/6 defectos reales (100 %)** en `46,6 s` de mediana y `\$0,044` en total, superando a `pytest + mutmut` (`5/6`), `pytest + Hypothesis` (`5/6`, `\$0,068`) y **`pytest + MutantQA` (`1/6`)**. Una traza diagnóstica de 15 turnos sobre `quixbugs:kth` demostró la causa exacta: MutantQA eliminó `11/12` mutantes en su primera corrida, pero el agente consumió **5 turnos** leyendo `SKILL.md`/`hunt.py` (herramienta fuera del preentrenamiento del modelo), **2 turnos** escribiendo `adapter.py` (`68 LOC` de mediana) y **4 turnos** parseando JSON porque `hunt.py` no tiene `--emit-pytest`; con 15 turnos sí logró `HIT` (`33` tests, `100 %` ramas). **Conclusión operativa:** hoy el cuello de botella agéntico de MutantQA es ergonómico (fricción de adaptador + falta de exportación directa a `pytest`), no de calidad del motor de búsqueda.

### Matriz de recomendación por escenario

| Escenario de ingeniería | Herramienta recomendada | Competidor más fuerte | Por qué conviene esta elección |
| --- | --- | --- | --- |
| **Flujo agéntico con LLM razonador bajo presupuesto acotado de turnos (≤10 turnos)** | **`pytest` solo** (o `+ mutmut` con ≥15 turnos) | `pytest + Hypothesis` | **6/6 (100 %)** en Track 5 con `0` líneas de adaptador y menor latencia (`46,6 s`, `\$0,044`); MutantQA hoy pierde turnos en onboarding/adaptador/JSON (`1/6` a 10 turnos). |
| **Pruebas automatizadas sin agente de funciones puras sin restricción de tamaño** | **`pytest` + `Hypothesis`** | `Random10` sobre generador propio | Mayor detección bruta (`71/81` con 50 ejemplos) en `<0,2 s` y sin mantener adaptador propietario. |
| **Endurecimiento de lógica crítica (pagos, precios, parsers, reglas) con suite compacta revisable** | **`MutantQA --no-witness-sharing --operators all`** | `Hypothesis` + `mutmut` | Máximo score en oráculo oculto (**94,0 %** en `Cosmic Ray`), evita la ilusión del 100 % de cobertura y entrega 3–15 tests legibles. |
| **Defectos de frontera numérica estrecha sin LLM (p. ej. umbrales `9995/10000`)** | **`MutantQA --search genetic` con `mutate()` local** | Búsqueda simbólica / fuzzing dirigido | Único método no-LLM que alcanzó **3/3 (100 %)** en `tqdm #9` frente a **0/3** de `Hypothesis 50` y `Random10`. |
| **Auditoría de suite existente en Python a nivel repositorio completo** | **`mutmut 3.10.0`** (o `Cosmic Ray` para reporte detallado) | `MutantQA --search none` | Cero adaptadores requeridos; `mutmut` muta módulos completos directamente contra `pytest` en `~3,6 s`. |
| **Generación clásica sin escribir adaptadores ni estrategias ni usar LLM** | **Ninguna herramienta clásica actual alcanzó calidad útil** (`Pynguin 0.48`: `0/36`) | Agentes LLM + `pytest` (**6/6** en Track 5) | `Pynguin 0.48` falló en 36/36 ensayos con precondiciones semánticas (`13` timeouts, `14` sin tests elegibles). |

---

## 2. Inventario, Alcance y Estado de cada Track

Todas las corridas se ejecutaron en un entorno aislado (Ubuntu 24.04, 4 vCPUs, Python `3.12.16` y entorno dedicado Python `3.11.18` para `Pynguin 0.48.0`), conservando `main` intacto en `0473a803` (los borradores `Proposed` de ADR-015–017 no alteran código ejecutable).

| Track | Alcance y denominador | Estado | Notas clave de integridad |
| --- | --- | --- | --- |
| **T1 · Control interno y ablación** | `examples/agentic/checkout.py` (32/36 mutantes × 3 semillas × 20 configuraciones = 60 corridas) | **EJECUTADO** | Orden aleatorio por semilla, sin ejecuciones cronometradas simultáneas. |
| **T2 · Regresión `QuixBugs`** | 12 programas Python (`4257f44b`: 3 controles + 9 nuevos) × 3 semillas × 11 comparadores = 396 suites evaluadas | **EJECUTADO** | Doble replay en procesos limpios con observador estricto de precondiciones. |
| **T3A · `BugsInPy` Desarrollo + Localidad** | 8 defectos históricos (`tqdm` 2, 9; `youtube-dl` 11, 13, 27, 29, 33, 35) × 3 semillas = 24 ensayos + control de localidad en `tqdm #9` | **EJECUTADO** | Doble replay sobre archivos Git completos sin modificar. Separado de inéditos. |
| **T3B · `BugsInPy` Proyectos Inéditos** | 7 defectos elegibles en 3 repositorios inéditos (`httpie` 3, 5; `cookiecutter` 1; `thefuck` 1, 7, 9, 10) × 3 semillas = 21 ensayos | **EJECUTADO** | **Estricto anti-filtración:** adaptadores congelados por SHA-256 leyendo solo firmas/docstrings de la versión corregida (`httpie #1` excluido antes de puntuar por ausencia de `trim_filename` en revisión defectuosa). |
| **T4 · Motores y Oráculo Oculto** | Concordancia AST `MutantQA` vs. `mutmut 3.10.0` + oráculo independiente `Cosmic Ray` (281 mutantes en 5 objetivos) + `coverage.py` | **EJECUTADO** | Mismo pool congelado de `Cosmic Ray` para todos los generadores (denominador común). |
| **T5 · Flujo agéntico con LLM (`deepseek-reasoner`)** | 6 defectos reales (`httpie #5`, `thefuck #7/#9/#10`, `tqdm #9`, `quixbugs:kth`) × 4 brazos (`pytest`, `+Hypothesis`, `+mutmut`, `+MutantQA`) = 24 corridas + traza diagnóstica 15 turnos | **EJECUTADO** | Harness reproducible contra `api.deepseek.com` (`deepseek-reasoner` → `deepseek-flash` con razonamiento; binario Bun de `opencode` se bloqueó en `init` en el sandbox). Doble replay en procesos limpios y conteo exacto de tokens/USD. |
| **T6 · Prototipo `evaluation_log` (`0927b7ee`) y `TestGenEval`** | `/workspace/MutantQA-log/` y dataset oficial `TestGenEval` (1.210 archivos Docker) | **PARCIAL / BLOQUEADO** | El prototipo `0927b7ee` no existe en esta VM (se evaluó en vivo la retención en RAM ADR-014 en su lugar). Se verificó que el bloqueo HTTP 403 en `kjain14/testgenevallite` **ya no persiste** (`HTTP/2 200`, `gated=false`, parquets públicos descargables); queda pendiente la matriz Docker completa de 1.210 archivos. |
| **T7 · Referencias de investigación** | `DSpot` (Java), `MuTAP`, `Meta ACH` | **BIBLIOGRÁFICO** | Comparación metodológica por fuentes primarias sin equiparar métricas de protocolos distintos. |

---

## 3. Track 1 · Control Interno y Ablación de Arquitectura (`checkout.py`)

![Track 1: Aceleración y ablación de latencia y eficacia de mutación en checkout.py](./charts/chart1_speedup_ablation.png)

| Configuración (`--jobs 1`, `budget=500`, 3 semillas) | Revisión | Mediana reloj (s) | Rango (s) | Aceleración vs. `B1` | Mutantes eliminados | Casos gen. (+sup.) | Evaluaciones (caché hits) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `B0_none` (solo suite inicial) | `338e2b7a` | 5,27 | 5,07–6,10 | — | 20/32 | 0 | 0 (0) |
| `B0_anneal` | `338e2b7a` | 10,24 | 10,11–10,32 | 1,0× | 29/32 | 9 | 3.040 (0) |
| `B1_anneal` | `0c225981` | 10,65 | 10,45–13,27 | 1,0× | 29/32 | 9 | 3.040 (0) |
| `CUR_anneal --isolate-process` | `0473a803` | 14,37 | 14,13–14,69 | 0,74× | 29/32 | 5 | 2.662 (620) |
| `CUR_anneal --jobs 4` (4 workers) | `0473a803` | 1,20 | 1,19–1,21 | 8,9× | 29/32 | 7 | 2.998 (673) |
| `CUR_none` (solo suite inicial) | `0473a803` | 0,38 | 0,38–0,44 | 13,6× | 20/32 | 0 | 0 (0) |
| `CUR_anneal` (**default**) | `0473a803` | **0,74** | 0,74–1,11 | **14,3×** | 29/32 | 5 | 2.662 (620) |
| `CUR_anneal --no-cache` | `0473a803` | **0,73** | 0,73–0,73 | **14,6×** | 29/32 | 5 | 2.662 (0) |
| `CUR_anneal --no-witness-sharing` | `0473a803` | **0,75** | 0,75–1,25 | **14,2×** | 29/32 | 9 | 3.040 (687) |
| `CUR_anneal --no-cache --no-witness-sharing` | `0473a803` | **0,74** | 0,72–0,78 | **14,5×** | 29/32 | 9 | 3.040 (0) |
| `CUR_anneal --operators all` (ADR-013) | `0473a803` | **0,75** | 0,75–0,78 | **14,1×** | **31/36** (32 en s=44) | 4 | 3.178 (764) |
| `CUR_anneal --supplemental novel` (ADR-014) | `0473a803` | **0,74** | 0,71–0,75 | **14,3×** | 29/32 | 5 (+0) | 2.662 (620) |
| `CUR_anneal --supplemental random` (control) | `0473a803` | **0,76** | 0,73–0,87 | **14,0×** | 29/32 | 5 (+1) | 2.662 (620) |
| `CUR_genetic` | `0473a803` | **0,77** | 0,77–0,88 | **13,7×** | 27/32 | 4 | 3.071 (1.111) |
| `CUR_random` | `0473a803` | **0,73** | 0,73–0,77 | **14,5×** | 23/32 | 2 | 4.578 (1) |

**Atribución causal de componentes:**
- **El pool acotado de workers (ADR-011) explica ~99 % de la ganancia de velocidad** (`10,65 s → 0,74 s`, superando ampliamente el umbral pre-registrado de `≥ 2,0×`). En contraste, `--isolate-process` combinado con *witness sharing* es incluso más lento que `B1` (`14,37 s`) porque añade una pasada extra de procesos para el barrido de etapa 1a.
- **La memoización de entradas (ADR-012a)** ahorra `620–1.111` evaluaciones (`23–36 %`), pero en funciones puras de microsegundos el costo de serialización JSON neutraliza la ganancia de reloj (`0,73 s` sin caché vs. `0,74 s` con caché); su retorno real aparece únicamente en funciones objetivo costosas (`≥ 0,2 ms/llamada`).
- **El paralelismo `--jobs 4` empeora archivos chicos** (`1,20 s` vs. `0,74 s` en 32 mutantes) por el costo fijo de arrancar 4 workers persistentes, aunque sí acelera sujetos grandes como `tqdm #2` (95 mutantes).

---

## 4. Curva Costo-Beneficio y Comparativa en Defectos Reales (Tracks 2, 3A y 3B)

![Curva de Pareto: Detección real vs. latencia y tamaño de suite](./charts/chart2_recall_pareto.png)

![Comparativa por benchmark: QuixBugs vs. BugsInPy Desarrollo vs. BugsInPy Inéditos](./charts/chart3_benchmark_comparison.png)

### 4.1 Track 2 · Control de Regresión `QuixBugs` (12 programas × 3 semillas = 36 ensayos)

Incluye los 3 controles previos (`is_valid_parenthesization`, `max_sublist_sum`, `lis`) más 9 algoritmos diversos (`find_first_in_sorted`, `kth`, `quicksort`, `next_permutation`, `possible_change`, `levenshtein`, `longest_common_subsequence`, `sieve`, `pascal`). Todas las suites se calificaron con doble replay en subprocesos limpios y observador estricto de precondiciones (`0` pruebas inestables).

| Comparador | Defectos únicos | Aciertos por semilla | Mediana reloj (s) | p95 reloj (s) | Mediana casos | Sin tests elegibles | Errores / timeouts |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **`Hypothesis 50`** | **12/12** | **36/36 (100,0 %)** | 0,17 | 0,31 | 50,0 | 0 | 0 |
| **`MutantQA --no-share`** | **12/12** | **33/36 (91,7 %)** | 0,71 | 6,56 | 15,5 | 0 | 0 |
| `Random10` | 11/12 | 32/36 (88,9 %) | <0,01 | <0,01 | 10,0 | 0 | 0 |
| `Hypothesis 10` | 11/12 | 31/36 (86,1 %) | 0,04 | 0,12 | 10,0 | 0 | 0 |
| `MutantQA +sup novel` | 11/12 | 30/36 (83,3 %) | 0,64 | 3,74 | 3,0 | 0 | 0 |
| `MutantQA +sup random` | 11/12 | 29/36 (80,6 %) | 0,65 | 3,77 | 3,5 | 2 | 0 |
| `MutantQA default` | 11/12 | 28/36 (77,8 %) | 0,65 | 3,71 | 3,0 | 2 | 0 |
| `MutantQA genetic` | 11/12 | 28/36 (77,8 %) | 0,65 | 4,72 | 3,5 | 2 | 0 |
| `MutantQA +ops all` | 11/12 | 27/36 (75,0 %) | 0,67 | 4,46 | 3,0 | 2 | 0 |
| `Matched` (mismo tamaño que default) | 11/12 | 21/36 (58,3 %) | <0,01 | <0,01 | 3,0 | 1 | 0 |
| `Pynguin 0.48` (con tipos, 5 s) | 0/12 | 0/36 (0,0 %) | 6,11 | 20,02 | 1,0 | 14 | 13 |

**Hallazgos clave en Track 2:**
- **Evidencia a favor de MutantQA:** A igualdad exacta de tamaño de suite (`3` casos), MutantQA supera a `Matched` por **+19,4 pp (`28/36` vs. `21/36`)** y por **+25,0 pp con `--supplemental novel` (`30/36`)**. Además, **`MutantQA --no-share` detectó `kth` (2/3) y `longest_common_subsequence` (3/3)** donde `Random10` (0/3 en `kth`) y `Hypothesis 10` (0/3 en `kth`, 1/3 en `lcs`) fallaron.
- **Contraevidencia sobre ADR-012 (*witness sharing*):** Activar *witness sharing* por defecto hizo caer `is_valid_parenthesization` de **2/3 a 0/3**, `lis` de **3/3 a 2/3**, `kth` de **2/3 a 1/3** y `possible_change` de **2/3 a 1/3** (`33/36 → 28/36`, **−13,9 pp**), mientras solo ahorró `0,06 s` en mediana (`0,71 s → 0,65 s`).
- **Contraevidencia sobre `Pynguin 0.48`:** Incluso con anotaciones de tipo explícitas, las firmas Python no codifican precondiciones semánticas (`arr` ordenado, `0 <= k < len(arr)`, alfabeto `"()"`), resultando en **0/36** detecciones válidas (`13` timeouts en búsqueda binaria/recursión, `14` sin tests elegibles, `9` fallos de detección).

### 4.2 Track 3A · `BugsInPy` Desarrollo (8 defectos históricos × 3 semillas = 24 ensayos)

Reproducción en vivo sobre archivos Git completos de `tqdm` (#2, #9) y `youtube-dl` (#11, #13, #27, #29, #33, #35) con `budget=100` y `mutate()` de remuestreo (mismo protocolo diagnóstico previo), más el control explícito de localidad en `tqdm #9` (`budget=500`).

| Comparador | Defectos únicos | Aciertos por semilla | Casos totales (+sup.) | Mediana reloj (s) | p95 reloj (s) | Observación destacada |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| **`Hypothesis 50`** | 7/8 | **20/24 (83,3 %)** | 1.146 (0) | 0,15 | 0,25 | Máxima detección con ~48 casos/ensayo; falla 0/3 en `tqdm #9` y en `yt-dl #27 s=42`. |
| `Random10` | 7/8 | 18/24 (75,0 %) | 240 (0) | <0,01 | <0,01 | Reproduce exactamente el antecedente `18/24`. |
| `Hypothesis 10` | 6/8 | 17/24 (70,8 %) | 240 (0) | 0,03 | 0,07 | Falla 0/3 en `youtube-dl #13` (`urljoin`) y `tqdm #9`. |
| **`MutantQA +novel --no-share`** | **7/8** | **17/24 (70,8 %)** | 320 (+5) | 1,88 | 21,95 | **Reproduce en vivo la recuperación `17/24` de ADR-014 (`yt-dl #35`: 3/3).** |
| `MutantQA +sup novel` | 7/8 | 16/24 (66,7 %) | 108 (+5) | 2,56 | 25,11 | **+6 ensayos (+25 pp) sobre `Matched` con casi el mismo tamaño (`108` vs `103`).** |
| `MutantQA --no-share` | 6/8 | 14/24 (58,3 %) | 315 (0) | 1,94 | 21,49 | Reproduce exactamente `B1` (`14/24`, 315 casos); único que atrapa `yt-dl #27 s=42`. |
| `MutantQA +ops all` | 7/8 | 14/24 (58,3 %) | 107 (0) | 3,26 | 26,47 | Detecta 1/3 adicional en `youtube-dl #35`. |
| `MutantQA default` | 6/8 | 13/24 (54,2 %) | 103 (0) | 2,66 | 24,57 | Pierde `yt-dl #27 s=42` por *witness sharing* y es más lento que `--no-share` en `--jobs 4`. |
| `MutantQA +sup random` | 6/8 | 13/24 (54,2 %) | 115 (+12) | 2,55 | 24,99 | 0 ganancia pese a añadir +12 casos (vs. +3 ensayos de `novel` con solo +5 casos). |
| `Matched` (mismo tamaño) | 4/8 | 10/24 (41,7 %) | 103 (0) | <0,01 | <0,01 | Pierde 2–3 defectos únicos frente a MutantQA al mismo tamaño de suite. |

### 4.3 Track 3B · `BugsInPy` Proyectos Inéditos (Protocolo Anti-Filtración)

Evaluación ciega sobre **3 proyectos nunca vistos durante el desarrollo ni en el estudio de selección** (`httpie`, `cookiecutter`, `thefuck`; 7 defectos elegibles × 3 semillas = 21 ensayos; `httpie #1` excluido antes de medir por ausencia de `trim_filename` en la revisión defectuosa). Todos los adaptadores se escribieron leyendo exclusivamente firmas y docstrings de la versión corregida (SHA-256 congelado).

| Comparador | Defectos únicos | Aciertos por semilla | Casos totales (+sup.) | Errores de herramienta | Mediana reloj (s) | Desempeño por proyecto (`httpie` / `cookiecutter` / `thefuck`) |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| **`Hypothesis 50`** | **5/7** | **15/21 (71,4 %)** | 876 (0) | 0 | 0,14 | `6/6` · `0/3` · `9/12` |
| `Hypothesis 10` | 5/7 | 14/21 (66,7 %) | 210 (0) | 0 | 0,03 | `5/6` · `0/3` · `9/12` |
| `Random10` | 5/7 | 12/21 (57,1 %) | 210 (0) | 0 | <0,01 | `4/6` · `0/3` · `8/12` |
| **`MutantQA +ops all`** (ADR-013) | **5/7** | **10/21 (47,6 %)** | 70 (0) | **0** | 1,27 | `4/6` · `0/3` · `6/12` (**rescata `thefuck #7` 2/3 con operador `MCR`**) |
| **`MutantQA --no-share`** | 4/7 | **10/21 (47,6 %)** | 126 (0) | 3 (`php_s`) | 1,26 | **`6/6` (3/3 en `httpie #5` vs. 1/3 `Random10`)** · `0/3` · `4/12` |
| `MutantQA +sup random` | 4/7 | 10/21 (47,6 %) | 72 (+9) | 3 (`php_s`) | 1,24 | `6/6` · `0/3` · `4/12` |
| `MutantQA +sup novel` (ADR-014) | 4/7 | 9/21 (42,9 %) | 64 (+1) | 3 (`php_s`) | 1,26 | `5/6` · `0/3` · `4/12` (**sin ganancia sobre default en inéditos**) |
| `MutantQA default` | 4/7 | 9/21 (42,9 %) | 63 (0) | 3 (`php_s`) | 1,27 | `5/6` · `0/3` · `4/12` |
| `Matched` (mismo tamaño) | 5/7 | 9/21 (42,9 %) | 66 (0) | 0 | <0,01 | `3/6` · `0/3` · `6/12` |

> [!WARNING]
> **Tres lecciones críticas de los proyectos inéditos (evidencia que limita el alcance del producto):**
> 1. **Los operadores por defecto (`ROR,AOR,CRP,NEG`) son ciegos a defectos de pertenencia (`in`/`not in`):** En `thefuck #7` (`return " -s " in command.script`), MutantQA por defecto falló con `0 mutantes generados` en 3/3 semillas. **`--operators all` (ADR-013) corrigió el fallo a 0 errores y detectó el bug real 2/3 veces** (`unique 4/7 → 5/7`).
> 2. **`--supplemental novel` (ADR-014) no generalizó fuera de parsers de fechas/cadenas con separadores:** En los 21 ensayos inéditos solo disparó 1 caso suplementario y mantuvo `9/21` (igual que default), confirmando que la heurística de separadores no es universal.
> 3. **El cuello de botella dominante es el diseño del dominio de entrada, no el algoritmo de búsqueda:** Ninguna herramienta (ni siquiera `Hypothesis 50`) detectó `cookiecutter #1` ni `thefuck #1` (`0/3` todos) porque el defecto requería estructuras ausentes en el generador escrito a ciegas desde la firma.

---

## 5. Track 4 · Motores de Mutación y Oráculo Oculto Independiente (`Cosmic Ray`)

![Track 4: Oráculo oculto independiente Cosmic Ray y concordancia con mutmut](./charts/chart4_hidden_oracle_and_coverage.png)

### 5.1 Concordancia y rendimiento entre motores (`checkout.py`)
- **Concordancia AST exacta (`MutantQA` vs. `mutmut 3.10.0`):** Sobre los **16 mutantes con AST idéntico** tras normalizar nombres, ambos motores coincidieron en **32/32 clasificaciones (100 %)** tanto con los 3 tests base como con la suite ampliada.
- **Denominadores distintos (no comparables como porcentajes crudos):** `MutantQA` default (`32` mutantes, `0,38 s` solo evaluación / `0,74 s` con búsqueda), `MutantQA --operators all` (`36` mutantes, `0,75 s`), `mutmut 3.10.0` (`38` mutantes, `3,60–4,21 s` solo evaluación), `Cosmic Ray 8.4.3` (`91` mutantes, `~28,5 s` solo evaluación).

### 5.2 Oráculo oculto independiente (`Cosmic Ray`, 281 mutantes en 5 objetivos) + Cobertura

Evaluar todas las suites contra un **tercer motor independiente** elimina el sesgo de «estudiar para el propio examen» y permite medir la fortaleza real bajo un denominador común:

| Generador | `checkout.py` (91 mut.) | `is_valid_parens` (31 mut.) | `max_sublist` (18 mut.) | `find_first` (97 mut.) | `quicksort` (44 mut.) | **Total agregado (281 mut.)** | Cobertura ramas (`checkout` / `Quix`) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| **`MutantQA --no-share`** | **84 (92,3 %)** | **28 (90,3 %)** | **18 (100 %)** | **91 (93,8 %)** | **43 (97,7 %)** | **264/281 (94,0 %)** | 75,0 % / 100 % |
| `Hypothesis 50` | 79 (86,8 %) | 27 (87,1 %) | 18 (100 %) | 91 (93,8 %) | 43 (97,7 %) | 258/281 (91,8 %) | **100 %** / 100 % |
| `MutantQA default` | 84 (92,3 %) | 26 (83,9 %) | 18 (100 %) | 83 (85,6 %) | 43 (97,7 %) | 254/281 (90,4 %) | 75,0 % / 100 % |
| `MutantQA +ops all` | 83 (91,2 %) | 26 (83,9 %) | 18 (100 %) | 81 (83,5 %) | 43 (97,7 %) | 251/281 (89,3 %) | 75,0 % / 100 % |
| `Hypothesis 10` | 78 (85,7 %) | 19 (61,3 %) | 18 (100 %) | 84 (86,6 %) | 43 (97,7 %) | 242/281 (86,1 %) | **100 %** / 100 % |
| `Random10` | 74 (81,3 %) | 9 (29,0 %) | 17 (94,4 %) | 76 (78,4 %) | 43 (97,7 %) | 219/281 (77,9 %) | 75,0 % / 100 % |
| `Matched` (mismo tamaño) | 74 (81,3 %) | 8 (25,8 %) | 13 (72,2 %) | 54 (55,7 %) | 26 (59,1 %) | 175/281 (62,3 %) | 75,0 % / 95,8 % |
| `Pynguin 0.48` *(3/4 obj.)* | *N/A* | 12 (38,7 %) | 13 (72,2 %) | *timeout* | 24 (54,5 %) | 49/93 (52,7 %) | *N/A* / 100 % |

> [!TIP]
> **La «ilusión del 100 % de cobertura» cuantificada:** En `is_valid_parenthesization`, `Random10` y `Matched` alcanzaron **100 % de cobertura de líneas y ramas**, pero solo eliminaron **29,0 % y 25,8 %** de los mutantes ocultos de `Cosmic Ray`, frente a **90,3 %** de `MutantQA --no-share`. De forma análoga, en `checkout.py`, `Hypothesis 50` logró **100 % de líneas y ramas** con 50 tests, pero cayó **−5,5 pp** detrás de los 5 tests generados por MutantQA (`86,8 %` vs. `92,3 %`) al dejar vivos mutantes de frontera exacta (`>= 10`, `>= 3000`).

---

## 6. Complementariedad (Jaccard), Guía Local y Estado del Arte

![Matriz de similitud de Jaccard y control de localidad en tqdm #9](./charts/chart5_jaccard_and_locality.png)

### 6.1 Solapamiento y detecciones exclusivas (81 ensayos reales combinados)
- **`MutantQA --no-share` (`57/81`) vs. `Random10` (`62/81`) — Jaccard `0,70`:**
  - **Exclusivos de `MutantQA --no-share` (8 ensayos):** `kth` (s=42, 43), `longest_common_subsequence` (s=44), `httpie #5` (s=42, 44), `thefuck #9` (s=43), `youtube-dl #27` (s=42) y `youtube-dl #29` (s=42).
  - **Exclusivos de `Random10` (13 ensayos):** `youtube-dl #35` (3/3, recuperables con `--supplemental novel`), `thefuck #7` (3/3, recuperables con `--operators all`), `youtube-dl #11` (2/3), `thefuck #9` (2/3), `youtube-dl #13` (1/3), `is_valid_parenthesization` (1/3) y `possible_change` (1/3).
  - **Unión combinada (`MutantQA --no-share ∪ Random10`):** **70/81 (86,4 %)** — prácticamente iguala a `Hypothesis 50` (`71/81`) con menos de un tercio de los casos.
- **`MutantQA --no-share` vs. `Hypothesis 10` (`62/81`) — Jaccard `0,72`:** MutantQA aporta **7 detecciones exclusivas** (`kth` ×2, `lcs` ×2, `httpie #5`, `yt-dl #13`, `yt-dl #27`).

### 6.2 Condición necesaria para que la búsqueda guiada supere al muestreo (`tqdm #9`)
En `tqdm #9` (`format_sizeof`, frontera `9995..9999` dentro de `1..10000`, `budget=500`), **el algoritmo de búsqueda solo supera al azar si `mutate()` realiza pasos locales**:
- Con `mutate()` de remuestreo: `anneal` **0/3**, `genetic` **0/3**, `random` **1/3** (igual que azar).
- Con `mutate()` de paso local (`±1, ±10, ±100, ±1000`): **`genetic` alcanza 3/3 (100 %)** en `1,36 s`, frente a **0/3** de `Random10` y **0/3** de `Hypothesis 50`.

### 6.3 Track 5 · Evaluación Agéntica en Vivo (`deepseek-reasoner`, 24 corridas reales)

![Track 5: Comparativa agéntica en vivo con DeepSeek Reasoner](./charts/chart6_agentic_track5.png)

Se ejecutó el mismo harness agéntico minimalista (`read_file`, `write_file`, `run_bash`, tope de **10 turnos** y **120 s**, `max_tokens=16384`, `model="deepseek-reasoner"`, sin historial Git ni parches ni versión defectuosa visible) sobre **6 defectos reales** (`httpie #5`, `thefuck #7`, `thefuck #9`, `thefuck #10`, `tqdm #9` y `quixbugs:kth`). Cada `test_subject.py` final fue verificado mediante doble replay en subprocesos limpios (`0` pruebas inestables).

| Brazo agéntico (`deepseek-reasoner`, 10 turnos) | Defectos reales detectados | Suites válidas en `fixed` | Mediana reloj (s) | Mediana tokens (razonamiento total) | Costo total (6 tareas) | Mediana LOC adaptador | Mediana LOC suite | Cobertura ramas promedio |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **`Agente + pytest solo`** | **6/6 (100,0 %)** | **6/6** | **46,6 s** | 83.528 (29.597) | **\$0,0436** | **0** | 290,0 | 71,1 % |
| `Agente + mutmut 3.10` | 5/6 (83,3 %) | 5/6 | 54,3 s | 82.743 (27.006) | **\$0,0412** | **0** | 203,0 | 65,3 % |
| `Agente + Hypothesis` | 5/6 (83,3 %) | 5/6 | 82,9 s | 115.528 (77.889) | \$0,0684 | **0** | 291,5 | 65,3 % |
| `Agente + MutantQA` (`--no-share --ops all`) | **1/6 (16,7 %)** | 1/6 | 25,7 s | 67.842 (12.499) | \$0,0311 | **67,5** | 0,0 *(5/6 `no_suite`)* | 60,0 % *(1/6)* |

*Nota de costos:* calculados con tarifas oficiales de DeepSeek (`\$0,28/1M` entrada sin caché, `\$0,028/1M` entrada con caché, `\$0,42/1M` salida). Costo total combinado de las 24 corridas: **\$0,184 USD**.

**Diagnóstico causal de la brecha (`1/6` vs. `6/6`):**
1. **Un LLM razonador ya cubre muchas fronteras leyendo el código:** `Agente + pytest solo` detectó los 6 defectos —incluido `tqdm #9` (`999,5`, donde `Hypothesis 50` sin agente obtuvo `0/3`) y `quixbugs:kth` en solo `11,0 s` y `\$0,0016`— porque leyó directamente los umbrales de la función corregida.
2. **La falla de `Agente + MutantQA` a 10 turnos fue 100 % fricción ergonómica, no falla del motor:** La traza diagnóstica de **15 turnos** sobre `quixbugs:kth` reveló el desglose exacto:
   - **Turnos 1–5 (impuesto de onboarding):** al no existir MutantQA en el preentrenamiento del modelo, el agente gastó 5 turnos leyendo `SKILL.md` y `hunt.py` para entender el contrato de `adapter.py`.
   - **Turnos 6–9 (adaptador + caza):** escribió `adapter.py` y ejecutó `hunt.py`, que **eliminó 11/12 mutantes en su primera corrida** (`<1 s`).
   - **Turnos 10–14 (impuesto de exportación JSON):** porque `hunt.py` imprime JSON crudo sin un flag `--emit-pytest`, el agente gastó 4 turnos escribiendo comandos de parseo e inspeccionando el mutante equivalente `m002`.
   - **Turno 15:** finalmente escribió `test_subject.py` → **HIT verificado (`33 passed` en fixed, `18 failed` en buggy, `100 %/100 %` cobertura)**.

### 6.4 Referencias bibliográficas (Estado: `BIBLIOGRÁFICO`)

| Sistema | Lenguaje / Ámbito | Mecanismo principal | Comparación frente a MutantQA |
| --- | --- | --- | --- |
| **DSpot** *(Baudry et al.)* | Java (JUnit) | Amplificación de tests existentes mutando entradas y agregando aserciones de regresión para matar mutantes PIT. | No exige adaptador manual porque amplifica tests Java existentes; requiere suites iniciales ricas y compilación JVM. |
| **MuTAP** *(Dakhel et al., 2024)* | Python | Bucle iterativo LLM + `mutmut`: genera tests con LLM y re-promptea con los mutantes sobrevivientes. | Elimina el adaptador manual a costa de llamadas LLM iterativas (costo variable en tokens y riesgo de alucinación/flakiness). |
| **Meta ACH** *(Alshahwan et al., 2025)* | C++/Hack/Java (industrial) | Mutación dirigida a **hipótesis de fallo específicas** (privacidad, seguridad) + generación con LLM y filtrado de equivalentes. | Ataca directamente el problema que vimos en `youtube-dl #35` (mutantes sintácticos genéricos que no modelan el defecto real), pero requiere infraestructura LLM a escala y operadores de dominio. |

---

## 7. Tres Decisiones Priorizadas por Impacto y Costo

| Prioridad | Decisión propuesta | Impacto esperado | Costo estimado | Evidencia directa que la respalda |
| --- | --- | --- | --- | --- |
| **P0 · Inmediata (ADR-015 ya redactado como `Proposed`)** | **Corregir los defaults del motor:** pasar *witness sharing* a opt-in (`--witness-sharing`) y **promover `MCR` (`in`/`not in`) y `LOR` (`and`/`or`) al conjunto de operadores por defecto**. *(Pendiente de aprobación humana según `AGENTS.md`.)* | **Alto:** recupera **+7 ensayos reales (+8,6 pp)** en 81 ensayos, sube `QuixBugs` de `11/12` a **`12/12`**, eleva el oráculo oculto `Cosmic Ray` de `90,4 %` a **`94,0 %`**, y elimina los errores `0 mutantes` en funciones con `in`/`not in` como `thefuck #7` (`+1` defecto inédito). | **Muy bajo** (<1 día; sobrecosto de reloj `+0,06 s` en mediana y más rápido en `--jobs 4`). | Tracks 2, 3A, 3B y 4: `--no-witness-sharing` ganó en los 4 tracks y `MCR` rescató `thefuck #7`. |
| **P1 · Corto plazo (ADR-016, ADR-017 + `--emit-pytest` + higiene CI)** | **1) Eliminar la fricción agéntica de 9 turnos demostrada en Track 5:** añadir `--emit-pytest <archivo>` en `hunt.py`, puente opcional `STRATEGY` hacia `Hypothesis` (ADR-016) y *shrinking* acotado post-kill (ADR-017). **2) Endurecer `.github/workflows/verify.yml`** con `push: branches: [main]` y `concurrency:` para eliminar cancelaciones en colas `macos-latest`. | **Crítico para adopción agéntica:** reduce el flujo agéntico de 15 turnos a ~4–5 turnos (haciendo viable a MutantQA dentro del presupuesto típico de un agente) y elimina falsos rojos de CI en macOS. | **Bajo–Medio** (2–3 días de ingeniería para `--emit-pytest` + bridge `Hypothesis` + *shrinking*; 10 minutos para el fix de CI). | Track 5 (`1/6` a 10 turnos por 9 turnos perdidos en onboarding/adaptador/JSON vs. `HIT` al turno 15), Track 3B (`0/3` por adaptador) e incidente CI `50306888705`/`50327019106`. |
| **P2 · Validación post-ergonomía (`TestGenEvalLite` + Track 5 v2)** | **Re-ejecutar Track 5 tras implementar ADR-015/016/017 y `--emit-pytest` sobre archivos multi-función de `TestGenEvalLite` (ya accesible vía HTTP 200):** medir si un agente con `MutantQA` sin fricción logra superar a `Agente + pytest` en archivos reales grandes donde la lectura estática del LLM deja escapar bordes ocultos. | **Decisivo para inversión de producto:** valida si eliminar el impuesto de 9 turnos convierte la superioridad de oráculo oculto (`94,0 %`) en ventaja neta en flujos agénticos de producción. | **Bajo–Medio** (~`\$1–3 USD` en DeepSeek API para 20–30 tareas de `TestGenEvalLite` + `BugsInPy`). | Track 5 (6 funciones chicas saturadas por `Agente + pytest` 6/6) y verificación `HTTP/2 200` en `kjain14/testgenevallite`. |

---

### Artefactos de reproducibilidad incluidos en este informe
Los scripts, el protocolo pre-registrado, los datos crudos por corrida en JSON y los 6 gráficos de alta resolución están archivados en esta carpeta:
- Protocolo pre-registrado: [protocol.md](./protocol.md)
- Resumen técnico y comandos de reproducción (inglés): [RESULTS.md](./RESULTS.md)
- Propuestas de ADR redactadas (`Proposed`): [architecture-decisions.mdx](../../mintlify/architecture-decisions.mdx)
- Scripts de evaluación y generación de gráficos: [`./scripts/`](./scripts/)
- Gráficos de alta resolución (PNG): [`./charts/`](./charts/)
- Datos crudos JSON: [exp1_checkout.json](./results/exp1_checkout.json) · [exp2_quixbugs.json](./results/exp2_quixbugs.json) · [exp3a_bugsinpy_dev.json](./results/exp3a_bugsinpy_dev.json) · [exp3b_bugsinpy_heldout.json](./results/exp3b_bugsinpy_heldout.json) · [exp4_engines.json](./results/exp4_engines.json) · [exp5_agentic_deepseek.json](./results/exp5_agentic_deepseek.json)
