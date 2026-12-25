---
description: Regla estructural de Git para prohibir commits directos en main/master.
---

# Regla Estructural de Git: Prohibido commitear en `main`

* **Nunca** ejecutes `git commit` directamente sobre la rama `main` (ni `master`).
* Antes de preparar o crear cualquier commit:
  1. Verifica la rama activa con `git branch --show-current`.
  2. Si la rama activa es `main` (o `master`), **detente** antes de commitear y crea o cámbiate a una rama de trabajo (`feat/...`, `fix/...`, etc.), o pregunta al usuario qué rama usar.
  3. Continúa siempre el desarrollo y los commits sobre la rama de feature activa.
* Esta regla aplica a todas las tareas y sesiones dentro de este repositorio, salvo que el usuario la modifique explícitamente.
