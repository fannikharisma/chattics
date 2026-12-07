-- KPI Grain is a fixed scale so two KPIs can be compared.
-- Finest to coarsest: day < week < month < quarter < year.
alter table kpis
    add constraint kpis_grain_check
    check (grain in ('day', 'week', 'month', 'quarter', 'year'));
