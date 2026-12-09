def normalize_title_to_category(title: str) -> str:
    """Map arbitrary titles into a compact normalized category string.

    Categories:
    - attorney
    - counsel
    - partner
    - director_manager
    - coordinator_assistant
    - paralegal
    - executive
    - associate_analyst
    - consultant
    - intern
    - academic
    - operations
    - other
    """
    if not title:
        return 'other'

    t = title.strip().lower()

    # Quick keyword lists
    if any(k in t for k in ['attorney', 'trial attorney', 'staff attorney']):
        return 'attorney'
    if any(k in t for k in ['of counsel', 'general counsel', 'counsel']):
        return 'counsel'
    if any(k in t for k in ['partner', 'shareholder']):
        return 'partner'
    if any(k in t for k in ['director', 'manager', 'managing director', 'practice director', 'operations director']):
        return 'director_manager'
    if any(k in t for k in ['paralegal']):
        return 'paralegal'
    if any(k in t for k in ['coordinator', 'assistant', 'secretary']):
        return 'coordinator_assistant'
    if any(k in t for k in ['ceo', 'coo', 'cfo', 'president', 'vice president', 'vp ', 'head of']):
        return 'executive'
    if any(k in t for k in ['associate', 'analyst', 'research associate', 'legal associate']):
        return 'associate_analyst'
    if any(k in t for k in ['consultant', 'advisor']):
        return 'consultant'
    if any(k in t for k in ['intern', 'trainee', 'summer associate']):
        return 'intern'
    if any(k in t for k in ['professor', 'lecturer', 'researcher', 'dean']):
        return 'academic'
    if any(k in t for k in ['office manager', 'administrator', 'hr', 'recruiting', 'marketing']):
        return 'operations'

    return 'other'
