# apps/custody/admin.py
from django.contrib import admin
from apps.custody.models import Employee, ConsumerCustody

@admin.register(Employee)
class EmployeeAdmin(admin.ModelAdmin):
    list_display = (
        'employee_code',
        'name_ar',
        'name_en',
        'email',
        'status',
        'get_branch',
        'get_sector',
        'get_department',
        'created_at',
    )
    list_filter = (
        'status',
        'branch_structure__branch',
        'branch_structure__sector',
        'branch_structure__department',
    )
    search_fields = (
        'employee_code',
        'name_ar',
        'name_en',
        'email',
    )
    readonly_fields = ('created_at', 'updated_at')
    ordering = ('employee_code',)

    @admin.display(description='Branch')
    def get_branch(self, obj):
        if obj.branch_structure and obj.branch_structure.branch:
            return getattr(obj.branch_structure.branch, 'name_en', None) or getattr(obj.branch_structure.branch, 'name', None) or str(obj.branch_structure.branch)
        return "—"

    @admin.display(description='Sector')
    def get_sector(self, obj):
        if obj.branch_structure and obj.branch_structure.sector:
            return getattr(obj.branch_structure.sector, 'sector_name', None) or getattr(obj.branch_structure.sector, 'name', None) or str(obj.branch_structure.sector)
        return "—"

    @admin.display(description='Department')
    def get_department(self, obj):
        if obj.branch_structure and obj.branch_structure.department:
            return getattr(obj.branch_structure.department, 'name', None) or str(obj.branch_structure.department)
        return "—"


@admin.register(ConsumerCustody)
class ConsumerCustodyAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'asset',
        'get_assigned_to',
        'action_type',
        'assignment_date',
        'return_date',
        'assigned_by',
        'created_at',
    )
    list_filter = (
        'action_type',
        'assignment_date',
        'return_date',
        'branch_structure__branch',
    )
    search_fields = (
        'asset__serial_number',
        'asset__asset_code',
        'asset__brand',
        'employee__employee_code',
        'employee__name_ar',
        'employee__name_en',
        'notes',
        'reason',
    )
    raw_id_fields = ('asset', 'employee', 'branch_structure', 'assigned_by')
    readonly_fields = ('created_at', 'updated_at')
    ordering = ('-created_at',)

    @admin.display(description='Assigned To')
    def get_assigned_to(self, obj):
        if obj.employee:
            return f"Emp: {obj.employee.name_en or obj.employee.name_ar} ({obj.employee.employee_code})"
        elif obj.branch_structure:
            return f"Structure ID: {obj.branch_structure.id} ({obj.branch_structure})"
        return "Unassigned / Stock"