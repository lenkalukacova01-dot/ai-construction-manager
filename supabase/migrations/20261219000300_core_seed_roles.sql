-- =====================================================================
-- Katalóg oprávnení a systémové roly podľa schválenej matice (verzia MVP 1).
-- Ďalšie moduly (dochádzka, sklad, financie ...) pridávajú oprávnenia vo
-- vlastných migráciách.
-- Konvencia: modul.akcia[.rozsah], rozsah = all | assigned | team | own
-- =====================================================================

INSERT INTO core.permissions (code, module, description, is_sensitive) VALUES
  ('org.settings.manage',              'core',        'Spravovať údaje a nastavenia firmy', true),
  ('org.integrations.manage',          'core',        'Nastavovať integrácie', true),
  ('org.owner.assign',                 'core',        'Prideliť rolu vlastníka', true),
  ('users.read',                       'core',        'Zobraziť používateľov firmy', false),
  ('users.invite',                     'core',        'Pozývať používateľov', false),
  ('users.manage',                     'core',        'Meniť roly, blokovať a deaktivovať používateľov', true),
  ('roles.manage',                     'core',        'Vytvárať vlastné roly a meniť ich oprávnenia', true),
  ('audit.read',                       'core',        'Čítať auditný záznam', true),
  ('data.export',                      'core',        'Exportovať dáta firmy', true),
  ('dashboard.company.read',           'dashboard',   'Firemný dashboard', false),
  ('dashboard.finance.read',           'dashboard',   'Finančné ukazovatele firmy', true),
  ('project.create',                   'projects',    'Vytvárať projekty', false),
  ('project.read.all',                 'projects',    'Zobraziť všetky projekty', false),
  ('project.read.assigned',            'projects',    'Zobraziť pridelené projekty', false),
  ('project.update.all',               'projects',    'Upravovať všetky projekty', false),
  ('project.update.assigned',          'projects',    'Upravovať pridelené projekty', false),
  ('project.members.manage.all',       'projects',    'Spravovať tím ktoréhokoľvek projektu', false),
  ('project.members.manage.assigned',  'projects',    'Spravovať tím prideleného projektu', false),
  ('document.read.all',                'documents',   'Čítať dokumentáciu všetkých projektov', false),
  ('document.read.assigned',           'documents',   'Čítať dokumentáciu pridelených projektov', false),
  ('document.write.all',               'documents',   'Nahrávať a upravovať dokumentáciu všetkých projektov', false),
  ('document.write.assigned',          'documents',   'Nahrávať a upravovať dokumentáciu pridelených projektov', false),
  ('budget.read.all',                  'budgets',     'Čítať rozpočty všetkých projektov', true),
  ('budget.read.assigned',             'budgets',     'Čítať rozpočty pridelených projektov', true),
  ('budget.write.all',                 'budgets',     'Upravovať návrhy rozpočtov všetkých projektov', true),
  ('budget.write.assigned',            'budgets',     'Upravovať návrhy rozpočtov pridelených projektov', true),
  ('budget.approve.all',               'budgets',     'Schvaľovať rozpočty a zmluvnú cenu', true),
  ('budget.approve.assigned',          'budgets',     'Schvaľovať rozpočty pridelených projektov (limit)', true),
  ('controlling.read.all',             'controlling', 'Ekonomika všetkých projektov', true),
  ('controlling.read.assigned',        'controlling', 'Ekonomika pridelených projektov', true),
  ('controlling.margin.read',          'controlling', 'Marža a zisk na úrovni firmy', true);

INSERT INTO core.roles (code, name, description, is_system) VALUES
  ('owner',           'Vlastník / administrátor firmy', 'Najvyššia úroveň oprávnení v organizácii', true),
  ('project_manager', 'Projektový manažér',             'Vedie viac stavieb, schvaľuje v rámci limitu', true),
  ('site_manager',    'Stavbyvedúci',                    'Riadi pridelené stavby', true),
  ('foreman',         'Majster / vedúci pracovník',      'Riadi pridelený tím a úlohy', true),
  ('warehouse',       'Skladník',                        'Materiálové hospodárstvo a sklady', true),
  ('employee',        'Zamestnanec / robotník',          'Vlastné úlohy, dochádzka a hodiny', true),
  ('accountant',      'Účtovník / ekonóm',               'Faktúry, platby, finančné reporty', true),
  ('hr',              'HR / personálny pracovník',       'Personálna agenda a uzávierka dochádzky', true),
  ('subcontractor',   'Externý subdodávateľ',            'Iba vlastné pridelené práce', true);

-- Vlastník: všetky oprávnenia.
INSERT INTO core.role_permissions (role_id, permission_code)
SELECT r.id, p.code FROM core.roles r CROSS JOIN core.permissions p WHERE r.code = 'owner' AND r.organization_id IS NULL;

INSERT INTO core.role_permissions (role_id, permission_code)
SELECT r.id, x.code
FROM core.roles r
JOIN (VALUES
  ('project_manager', 'users.read'), ('project_manager', 'dashboard.company.read'),
  ('project_manager', 'project.create'), ('project_manager', 'project.read.assigned'),
  ('project_manager', 'project.update.assigned'), ('project_manager', 'project.members.manage.assigned'),
  ('project_manager', 'document.read.assigned'), ('project_manager', 'document.write.assigned'),
  ('project_manager', 'budget.read.assigned'), ('project_manager', 'budget.write.assigned'),
  ('project_manager', 'controlling.read.assigned'),

  ('site_manager', 'users.read'),
  ('site_manager', 'project.read.assigned'), ('site_manager', 'project.update.assigned'),
  ('site_manager', 'document.read.assigned'), ('site_manager', 'document.write.assigned'),
  ('site_manager', 'budget.read.assigned'), ('site_manager', 'budget.write.assigned'),
  ('site_manager', 'controlling.read.assigned'),

  ('foreman', 'project.read.assigned'), ('foreman', 'document.read.assigned'),
  ('warehouse', 'project.read.assigned'),
  ('employee', 'project.read.assigned'),

  ('accountant', 'dashboard.company.read'), ('accountant', 'dashboard.finance.read'),
  ('accountant', 'project.read.all'), ('accountant', 'budget.read.all'), ('accountant', 'controlling.read.all'),

  ('hr', 'users.read'), ('hr', 'users.invite'),

  ('subcontractor', 'project.read.assigned')
) AS x (role_code, code) ON x.role_code = r.code AND r.organization_id IS NULL;
