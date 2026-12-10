from django.db import transaction
from django.utils import timezone
from django.db.models import Q, OuterRef, Subquery
from django.core.exceptions import ObjectDoesNotExist
from django.db.models.functions import Cast
from django.db.models import IntegerField
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework import status
from django.utils import timezone
from apps.inventory.models import InventoryTransactionLog
from apps.organization.models import BranchStructure
from apps.hardware_specs.models import BaseAsset,PrinterAsset
from .models import ConsumerCustody
from .serializers import CustodyAssignmentLookupSerializer
from apps.custody.models import Employee
###########################################################
## Custody Management API Views
###########################################################
@api_view(['POST'])
@permission_classes([IsAuthenticated])
def add_new_employee(request):
    try:

        # 🔒 Authorization Check
        if not request.user.has_perm('custody.add_employee'):
            return Response(
                {"error": "You do not have permission to register a new employee."}, 
                status=status.HTTP_403_FORBIDDEN
            )

        # ... (rest of your add_new_employee code remains exactly the same) ...
        emp_code = request.data.get('employee_code')
        name_ar = request.data.get('employee_name_ar')
        name_en = request.data.get('employee_name_en')
        email = request.data.get('email')
        
        branch_id = request.data.get('branch_id')
        sector_id = request.data.get('sector_id')
        department_id = request.data.get('department_id')
        branch_structure_id = request.data.get('branch_structure_id')
        print("emp_code",emp_code)
        print("name_ar",name_ar)
        if not emp_code or not name_ar:
            return Response({"error": "employee_code and employee_name_ar are required fields."}, status=status.HTTP_400_BAD_REQUEST)

        if Employee.objects.filter(employee_code=emp_code).exists():
            return Response({"error": f"Employee with code '{emp_code}' already exists."}, status=status.HTTP_400_BAD_REQUEST)

        structure_obj = None
        if branch_structure_id:
            try:
                structure_obj = BranchStructure.objects.get(id=branch_structure_id)
            except BranchStructure.DoesNotExist:
                return Response({"error": "Selected branch_structure_id does not exist."}, status=status.HTTP_400_BAD_REQUEST)
        elif branch_id and department_id:
            lookup_filters = {'branch_id': branch_id, 'department_id': department_id}
            if sector_id:
                lookup_filters['sector_id'] = sector_id
            structure_obj, created = BranchStructure.objects.get_or_create(**lookup_filters)

        new_emp = Employee.objects.create(
            employee_code=emp_code,
            name_ar=name_ar,
            name_en=name_en if name_en else "",
            email=email,
            branch_structure=structure_obj
        )

        return Response({"message": "Employee recorded successfully.", "employee_code": new_emp.employee_code}, status=status.HTTP_201_CREATED)

    except Exception as e:
        return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

from rest_framework.pagination import PageNumberPagination
    
class EmployeePagination(PageNumberPagination):
    page_size = 10
    page_size_query_param = 'page_size'
    max_page_size = 100

from django.db.models import Case, IntegerField, Q, Value, When
from django.db.models.functions import Cast


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def unique_employee_list(request):
    """
    Paginated, searchable, and filterable endpoint for employee management.
    """
    if not request.user.has_perm('custody.view_employee'):
        return Response({"error": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)

    try:
        # 1. Base Queryset
        queryset = Employee.objects.select_related(
            'branch_structure__branch',
            'branch_structure__sector',
            'branch_structure__department'
        ).all()

        # 2. Inactive Employee Filter (Default: Active only unless checkbox checked)
        include_inactive = request.query_params.get('include_inactive', 'false').lower() == 'true'
        # if not include_inactive:
        #     queryset = queryset.filter(status='active')

        # 3. Dropdown Filtering
        branch_id = request.query_params.get('branch_id') or request.query_params.get('branch')
        sector_id = request.query_params.get('sector_id') or request.query_params.get('sector')
        dept_id = request.query_params.get('department_id') or request.query_params.get('department')
        status_filter = request.query_params.get('status')

        if branch_id and branch_id.strip():
            queryset = queryset.filter(branch_structure__branch_id=branch_id.strip())
        if sector_id and sector_id.strip():
            queryset = queryset.filter(branch_structure__sector_id=sector_id.strip())
        if dept_id and dept_id.strip():
            queryset = queryset.filter(branch_structure__department_id=dept_id.strip())

        if status_filter and status_filter.strip():
            status_list = [s.strip() for s in status_filter.split(',')]
            queryset = queryset.filter(status__in=status_list)

        # 4. Search Filter (Code, Name, Email)
        search_query = request.query_params.get('search')
        if search_query and search_query.strip():
            term = search_query.strip()
            queryset = queryset.filter(
                Q(employee_code__icontains=term) |
                Q(name_ar__icontains=term) |
                Q(name_en__icontains=term) |
                Q(email__icontains=term)
            )

        # Numeric ordering by employee_code (1, 2, 3 ... 9999) with safe fallback for non-numeric values
        queryset = queryset.annotate(
            emp_code_num=Case(
                When(employee_code__regex=r'^\d+$', then=Cast('employee_code', IntegerField())),
                default=Value(999999999),
                output_field=IntegerField(),
            )
        ).order_by('emp_code_num', 'employee_code')

        # 5. Export All Resolution (Unpaginated)
        export_all = request.query_params.get('all', 'false').lower() == 'true'
        if export_all:
            data = [build_employee_dict(emp) for emp in queryset]
            return Response(data, status=status.HTTP_200_OK)

        # 6. Paginated Response
        paginator = EmployeePagination()
        page = paginator.paginate_queryset(queryset, request)

        data = [build_employee_dict(emp) for emp in page]
        return paginator.get_paginated_response(data)

    except Exception as e:
        return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


def build_employee_dict(emp):
    struct = emp.branch_structure
    return {
        "employee_code": emp.employee_code,
        "employee_name_ar": emp.name_ar,
        "employee_name_en": emp.name_en,
        "email": emp.email,
        "status": emp.status,
        "last_known_branch": getattr(struct.branch, 'name_en', getattr(struct.branch, 'name', None)) if struct and struct.branch else None,
        "last_known_branch_id": struct.branch_id if struct else None,
        "last_known_sector": getattr(struct.sector, 'sector_name', getattr(struct.sector, 'name', None)) if struct and struct.sector else None,
        "last_known_sector_id": struct.sector_id if struct else None,
        "last_known_department": getattr(struct.department, 'name', None) if struct and struct.department else None,
        "last_known_department_id": struct.department_id if struct else None,
    }

@api_view(['PATCH', 'POST'])
@permission_classes([IsAuthenticated])
def change_employee_structure(request, employee_code):
    """
    Dedicated API view to change an employee's Branch, Sector, and Department.
    Accepts either `structure_id` OR (`branch_id`, `sector_id`, `department_id`).
    """
    if not request.user.has_perm('custody.change_employee'):
        return Response(
            {"error": "You do not have permission to change employee structure."},
            status=status.HTTP_403_FORBIDDEN
        )

    try:
        employee = Employee.objects.select_related('branch_structure').get(employee_code=employee_code)

        structure_id = request.data.get('structure_id') or request.data.get('structureId')
        branch_id = request.data.get('branch_id') or request.data.get('branchId')
        sector_id = request.data.get('sector_id') or request.data.get('sectorId')
        department_id = request.data.get('department_id') or request.data.get('departmentId')

        if structure_id:
            target_structure = BranchStructure.objects.filter(id=structure_id).first()
            if not target_structure:
                return Response(
                    {"error": f"BranchStructure with ID '{structure_id}' does not exist."},
                    status=status.HTTP_404_NOT_FOUND
                )
        else:
            if not branch_id or not department_id:
                return Response(
                    {"error": "Both 'branch_id' and 'department_id' are required."},
                    status=status.HTTP_400_BAD_REQUEST
                )

            lookup = {
                'branch_id': branch_id,
                'department_id': department_id,
            }
            if sector_id:
                lookup['sector_id'] = sector_id

            target_structure = BranchStructure.objects.filter(**lookup).first()
            if not target_structure:
                # Create the structure combination if valid IDs exist
                target_structure, _ = BranchStructure.objects.get_or_create(**lookup)

        employee.branch_structure = target_structure
        employee.save(update_fields=['branch_structure', 'updated_at'])

        struct = employee.branch_structure
        return Response({
            "message": "Employee branch, sector, and department updated successfully.",
            "employee_code": employee.employee_code,
            "structure_id": struct.id,
            "branch_id": struct.branch_id,
            "branch_name": getattr(struct.branch, 'name_en', None) or getattr(struct.branch, 'name_ar', None),
            "sector_id": struct.sector_id,
            "sector_name": getattr(struct.sector, 'sector_name', None) or getattr(struct.sector, 'name_en', None),
            "department_id": struct.department_id,
            "department_name": getattr(struct.department, 'name', None) or getattr(struct.department, 'name_en', None),
        }, status=status.HTTP_200_OK)

    except Employee.DoesNotExist:
        return Response(
            {"error": f"Employee with code '{employee_code}' not found."},
            status=status.HTTP_404_NOT_FOUND
        )
    except Exception as e:
        return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def get_employee_by_code(request, employee_code):
    """
    API view to retrieve a single employee's profile by their unique employee_code.
    Safely handles dynamic branch, department, and status naming fields.
    """
    # 🔒 Authorization Check
    if not request.user.has_perm('custody.view_employee'):
        return Response(
            {"error": "You do not have permission to view employee details."}, 
            status=status.HTTP_403_FORBIDDEN
        )

    try:
        # استخدام select_related لجلب العلاقات المبطنة من جدول الربط المركزي الموحد
        employee = Employee.objects.select_related(
            'branch_structure__branch', 
            'branch_structure__department'
        ).get(employee_code=employee_code)
        
        # استخراج الهيكل التنظيمي المربوط بالموظف
        struct = employee.branch_structure
        
        # 🛡️ Safe Extraction for Branch Name (عبر الـ branch_structure)
        branch_name = None
        if struct and struct.branch:
            branch_name = (
                getattr(struct.branch, 'branch_name', None) or 
                getattr(struct.branch, 'name_en', None) or 
                getattr(struct.branch, 'name', None) or 
                str(struct.branch)
            )
        
        sector_name = None
        if struct and struct.sector:
            sector_name = (
                getattr(struct.sector, 'sector_name', None) or 
                getattr(struct.branch, 'name_en', None) or 
                getattr(struct.branch, 'name', None) or 
                str(struct.branch)
            )
        # 🛡️ Safe Extraction for Department Name (عبر الـ branch_structure)
        department_name = None
        if struct and struct.department:
            department_name = (
                getattr(struct.department, 'department_name', None) or 
                getattr(struct.department, 'name_en', None) or 
                getattr(struct.department, 'name', None) or 
                str(struct.department)
            )

        return Response({
            "employee_code": employee.employee_code,
            "employee_name_ar": employee.name_ar,
            "employee_name_en": employee.name_en,
            "email": employee.email,
            "status": employee.status,  # 🌟 تم إضافة حقل الحالة في الملف الشخصي للموظف هنا
            "last_known_branch": branch_name,
            "last_known_sector": sector_name,
            "last_known_department": department_name,
            "created_at": employee.created_at,
            "updated_at": employee.updated_at
        }, status=status.HTTP_200_OK)
        
    except Employee.DoesNotExist:
        return Response(
            {"error": f"Employee with code '{employee_code}' not found."},
            status=status.HTTP_404_NOT_FOUND
        )
    except Exception as e:
        return Response(
            {"error": str(e)},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )


@api_view(['DELETE'])
@permission_classes([IsAuthenticated])
def delete_employee(request, employee_code):
    """
    API view to safely delete an employee by their unique code.
    Blocks deletion if the employee holds active asset custody.
    """
    # 🔒 Authorization Check
    if not request.user.has_perm('custody.delete_employee'):
        return Response(
            {"error": "You do not have permission to delete an employee."}, 
            status=status.HTTP_403_FORBIDDEN
        )

    try:
        employee = Employee.objects.get(employee_code=employee_code)
        
        # Safety Check: Verify if employee has any unreturned asset custodies
        active_custody_exists = ConsumerCustody.objects.filter(
            employee=employee, 
            action_type='issue', 
            return_date__isnull=True
        ).exists()
        
        if active_custody_exists:
            return Response(
                {"error": f"Cannot delete employee {employee_code}. They currently hold active asset custody items that must be returned first."},
                status=status.HTTP_400_BAD_REQUEST
            )
            
        # Safe to delete if no active custody tracks exist
        employee.delete()
        return Response(
            {"message": f"Employee with code {employee_code} has been successfully removed from the system."},
            status=status.HTTP_200_OK
        )
        
    except Employee.DoesNotExist:
        return Response(
            {"error": f"Employee with code {employee_code} not found."},
            status=status.HTTP_404_NOT_FOUND
        )
    except Exception as e:
        return Response(
            {"error": str(e)},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )


@api_view(['PUT', 'PATCH'])
@permission_classes([IsAuthenticated])
def update_employee(request, employee_code):
    if not request.user.has_perm('custody.change_employee'):
        return Response(
            {"error": "You do not have permission to update employee details."}, 
            status=status.HTTP_403_FORBIDDEN
        )

    try:
        employee = Employee.objects.select_related('branch_structure').get(employee_code=employee_code)
        
        # 1. Update Name fields
        if 'name_ar' in request.data or 'nameAr' in request.data:
            employee.name_ar = request.data.get('name_ar') or request.data.get('nameAr', '')
            
        if 'name_en' in request.data or 'nameEn' in request.data:
            employee.name_en = request.data.get('name_en') or request.data.get('nameEn', '')

        # 2. Update Email & Status
        if 'email' in request.data:
            employee.email = request.data['email']
            
        if 'status' in request.data:
            employee.status = request.data['status']
            
        # 3. Branch / Sector / Department Structure Resolution
        structure_id = request.data.get('structure_id') or request.data.get('structureId')
        
        # Option A: Exact structure_id provided
        if structure_id:
            try:
                employee.branch_structure = BranchStructure.objects.get(id=structure_id)
            except BranchStructure.DoesNotExist:
                return Response({"error": f"Structure {structure_id} not found."}, status=status.HTTP_404_NOT_FOUND)

        # Option B: Individual branch_id, sector_id, or department_id provided
        elif any(k in request.data for k in ['branch_id', 'sector_id', 'department_id', 'branchId', 'sectorId', 'departmentId']):
            current_struct = employee.branch_structure
            
            # Merge incoming data with current existing structure fallbacks
            branch_id = request.data.get('branch_id') or request.data.get('branchId') or (current_struct.branch_id if current_struct else None)
            sector_id = request.data.get('sector_id') or request.data.get('sectorId') or (current_struct.sector_id if current_struct else None)
            department_id = request.data.get('department_id') or request.data.get('departmentId') or (current_struct.department_id if current_struct else None)

            # Build query filter
            lookup_filters = {}
            if branch_id:
                lookup_filters['branch_id'] = branch_id
            if department_id:
                lookup_filters['department_id'] = department_id
            if sector_id:
                lookup_filters['sector_id'] = sector_id

            target_structure = BranchStructure.objects.filter(**lookup_filters).first()
            
            if not target_structure:
                return Response(
                    {"error": "No matching Branch/Sector/Department structure combination found."}, 
                    status=status.HTTP_400_BAD_REQUEST
                )
            
            employee.branch_structure = target_structure

        employee.save()
        
        # Return populated details
        struct = employee.branch_structure
        return Response({
            "message": "Employee updated successfully.",
            "employee": {
                "employee_code": employee.employee_code,
                "name_ar": employee.name_ar,
                "name_en": employee.name_en,
                "email": employee.email,
                "status": employee.status,
                "structure_id": struct.id if struct else None,
                "branch_id": struct.branch_id if struct else None,
                "sector_id": struct.sector_id if struct else None,
                "department_id": struct.department_id if struct else None,
            }
        }, status=status.HTTP_200_OK)

    except Employee.DoesNotExist:
        return Response({"error": f"Employee {employee_code} not found."}, status=status.HTTP_404_NOT_FOUND)

############################################################################
## Asset Assignment API Views
############################################################################
@api_view(['POST'])
@permission_classes([IsAuthenticated])
def assign_asset_custody(request):
    """
    API view to issue an in-stock asset to an employee using their unique code.
    """
    # 🔒 Authorization Check
    if not request.user.has_perm('custody.add_consumercustody'):
        return Response(
            {"error": "You do not have permission to assign asset custody."}, 
            status=status.HTTP_403_FORBIDDEN
        )

    serial_number = request.data.get('serial_number')
    employee_code = request.data.get('employee_code')
    notes = request.data.get('notes', '')

    if not serial_number or not employee_code:
        return Response({"error": "Serial number and employee_code are required fields."}, status=status.HTTP_400_BAD_REQUEST)

    try:
        with transaction.atomic():
            asset = BaseAsset.objects.get(serial_number=serial_number)
            employee = Employee.objects.get(employee_code=employee_code)
            
            if asset.status != 'in_stock':
                return Response({"error": f"Asset with serial {serial_number} is already {asset.get_status_display()}"}, status=status.HTTP_400_BAD_REQUEST)

            ConsumerCustody.objects.create(
                asset=asset,
                employee=employee,
                action_type='issue',
                assignment_date=timezone.now().date(),
                assigned_by=request.user if request.user.is_authenticated else None,
                notes=notes
            )

            asset.status = 'assigned'
            asset.save()

            # Safely fetch branch/sector/department via employee.branch_structure
            bs = employee.branch_structure
            branch_name = getattr(bs.branch, 'name_en', getattr(bs.branch, 'name', None)) if bs and bs.branch else None
            sector_name = getattr(bs.sector, 'sector_name', getattr(bs.sector, 'name', None)) if bs and bs.sector else None
            dept_name = getattr(bs.department, 'name', None) if bs and bs.department else None

            # Create Inventory Transaction Log
            InventoryTransactionLog.objects.create(
                user=request.user if request.user.is_authenticated else None,
                action_type='Decreased',
                item_type='asset',
                hardware_asset=asset,
                inventory_item=None,
                quantity_changed=-1,
                new_total_quantity=0,
                notes=notes or f"Asset {serial_number} issued to employee {employee.name_en or employee.name_ar or employee_code}",
                consumer=employee.name_en or employee.name_ar or str(employee_code),
                branch=str(branch_name) if branch_name else None,
                sector=str(sector_name) if sector_name else None,
                department=str(dept_name) if dept_name else None
            )

        return Response({"message": f"Asset {serial_number} successfully assigned to employee {employee_code}."}, status=status.HTTP_201_CREATED)

    except BaseAsset.DoesNotExist:
        return Response({"error": f"Asset with serial {serial_number} not found."}, status=status.HTTP_404_NOT_FOUND)
    except Employee.DoesNotExist:
        return Response({"error": f"Employee with code {employee_code} not found."}, status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def assign_asset_to_structure(request):
    """
    API view to issue an in-stock asset DIRECTLY to a Branch, Sector, or Department layout.
    """
    # 🔒 Authorization Check
    if not request.user.has_perm('custody.add_consumercustody'):
        return Response(
            {"error": "You do not have permission to assign asset structure custody."}, 
            status=status.HTTP_403_FORBIDDEN
        )

    serial_number = request.data.get('serial_number')
    structure_id = request.data.get('structure_id')
    notes = request.data.get('notes', '')

    if not serial_number or not structure_id:
        return Response(
            {"error": "Both 'serial_number' and 'structure_id' are required fields."}, 
            status=status.HTTP_400_BAD_REQUEST
        )

    try:
        with transaction.atomic():
            asset = BaseAsset.objects.get(serial_number=serial_number)
            
            if asset.status != 'in_stock':
                return Response(
                    {"error": f"Asset {serial_number} cannot be assigned. Current status is: {asset.get_status_display() or asset.status}"}, 
                    status=status.HTTP_400_BAD_REQUEST
                )

            try:
                branch_structure = BranchStructure.objects.get(pk=structure_id)
            except BranchStructure.DoesNotExist:
                return Response(
                    {"error": f"Organizational Structure with ID {structure_id} does not exist."}, 
                    status=status.HTTP_404_NOT_FOUND
                )

            ConsumerCustody.objects.create(
                asset=asset,
                employee=None,
                branch_structure=branch_structure,
                action_type='issue',
                assignment_date=timezone.now().date(),
                assigned_by=request.user if request.user.is_authenticated else None,
                notes=notes
            )

            asset.status = 'assigned'
            asset.save()

            # Extract location details from the branch_structure relations
            branch_name = getattr(branch_structure.branch, 'name_en', getattr(branch_structure.branch, 'name', None)) if branch_structure.branch else None
            sector_name = getattr(branch_structure.sector, 'sector_name', getattr(branch_structure.sector, 'name', None)) if branch_structure.sector else None
            dept_name = getattr(branch_structure.department, 'name', None) if branch_structure.department else None

            # Create Inventory Transaction Log
            InventoryTransactionLog.objects.create(
                user=request.user if request.user.is_authenticated else None,
                action_type='Deacreased',
                item_type='asset',
                hardware_asset=asset,
                inventory_item=None,
                quantity_changed=-1,
                new_total_quantity=0,
                notes=notes or f"Asset {serial_number} assigned to structure layout {structure_id}",
                consumer=None,
                branch=str(branch_name) if branch_name else None,
                sector=str(sector_name) if sector_name else None,
                department=str(dept_name) if dept_name else None
            )

        return Response(
            {"message": f"Asset {serial_number} has been successfully assigned to structure layout ID {structure_id}."}, 
            status=status.HTTP_201_CREATED
        )

    except BaseAsset.DoesNotExist:
        return Response({"error": f"Asset with serial {serial_number} not found."}, status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def replace_consumer_asset(request):
    """
    API view to process hardware asset movements.
    - Does NOT modify existing historical custody rows (no return_date/notes updates).
    - Creates a NEW ConsumerCustody entry for tracking every movement.
    - Explicitly sets action_type='maintenance' on the log when repairing.
    - Updates BaseAsset status (maintenance/in_stock/assigned).
    """
    # Authorization Check
    if not request.user.has_perm('custody.change_consumercustody'):
        return Response(
            {"error": "You do not have permission to replace or swap custody assets."}, 
            status=status.HTTP_403_FORBIDDEN
        )

    old_serial = request.data.get('old_serial_number')
    new_serial = request.data.get('new_serial_number')
    requested_action = request.data.get('action_type', 'issue') 
    
    notes = request.data.get('notes', '')
    reason_input = request.data.get('reason', 'Hardware replacement / Swap')
    it_technician = request.user if request.user.is_authenticated else None

    # 1. Validation Safeguards
    if not old_serial:
        return Response({"error": "The old_serial_number is mandatory."}, status=status.HTTP_400_BAD_REQUEST)

    try:
        with transaction.atomic():
            # Fetch the old asset
            old_asset = BaseAsset.objects.get(serial_number=old_serial)
            
            # Fetch the new replacement asset ONLY if passed in payload
            new_asset = None
            if new_serial:
                new_asset = BaseAsset.objects.get(serial_number=new_serial)
                if new_asset.status != 'in_stock':
                    return Response({"error": f"Target replacement asset {new_serial} is not in stock"}, status=status.HTTP_400_BAD_REQUEST)

            # Search for the open historical trace (issue, upgrade, or maintenance)
            active_custody = old_asset.custody_history.filter(
                action_type__in=['issue', 'upgrade', 'maintenance'], 
                return_date__isnull=True
            ).first()
            
            if not active_custody:
                return Response({"error": f"No active custody trace available for asset {old_serial}"}, status=status.HTTP_400_BAD_REQUEST)

            current_date = timezone.now().date()

            # 2. Dynamically build clean system audit notes for the trace log
            is_offboarding = requested_action in ['layoff', 'retired', 'return', 'stock']
            is_maintenance = requested_action == 'maintenance' or 'repair' in reason_input.lower()
            
            if requested_action == 'retired':
                system_notes = "Returned automatically because employee retired."
            elif requested_action == 'layoff':
                system_notes = "Returned automatically because employee was laid off."
            elif new_serial and requested_action == 'upgrade':
                system_notes = f"Returned automatically because upgrade to asset S/N: {new_serial}."
            elif new_serial:
                system_notes = f"Returned automatically due to replacement with asset S/N: {new_serial}."
            else:
                system_notes = "Returned to maintenance/repair or stock."

            if notes:
                system_notes += f" Notes: {notes}"

            # Determine exact entry action_type for tracking record
            valid_action_choices = dict(ConsumerCustody.ACTION_CHOICES)
            if is_maintenance:
                entry_action_type = 'maintenance'
            elif requested_action in valid_action_choices:
                entry_action_type = requested_action
            else:
                entry_action_type = 'return'

            # 3. Create NEW custody tracking entry (Clear employee/branch if returning to stock/maintenance)
            # If there is no new replacement asset assigned, employee & branch MUST be None to clear assignment.
            is_returning_to_stock = not new_serial

            ConsumerCustody.objects.create(
                asset=old_asset,
                employee=None if is_returning_to_stock else active_custody.employee,
                branch_structure=None if is_returning_to_stock else active_custody.branch_structure,
                action_type=entry_action_type,
                assignment_date=current_date,
                assigned_by=it_technician,
                reason=reason_input,
                notes=system_notes
            )
            
            # 4. Update Old Asset Status in BaseAsset table
            if is_offboarding or (new_serial and requested_action == 'upgrade') or is_returning_to_stock:
                old_asset.status = 'in_stock'
            else:
                old_asset.status = 'maintenance'
                
            old_asset.save()

            # 5. Handle issuing the NEW asset ONLY if provided
            if new_asset:
                ConsumerCustody.objects.create(
                    asset=new_asset,
                    employee=active_custody.employee,
                    branch_structure=active_custody.branch_structure,
                    action_type='issue',
                    assignment_date=current_date,
                    assigned_by=it_technician,
                    reason=reason_input,
                    notes=f"Issued automatically to replace asset S/N: {old_serial}"
                )

                new_asset.status = 'assigned'
                new_asset.save()

        msg = "Asset successfully processed and status updated."
        return Response({"message": msg}, status=status.HTTP_200_OK)

    except BaseAsset.DoesNotExist:
        return Response({"error": "Failed to map requested serial numbers to existing objects."}, status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)   
@api_view(['POST'])
@permission_classes([IsAuthenticated])
def replace_structure_asset(request):
    """
    API view to process immediate hardware swap transactions safely for structural layout custody (Branch/Sector/Department).
    """
    # 🔒 Authorization Check
    if not request.user.has_perm('custody.change_consumercustody'):
        return Response(
            {"error": "You do not have permission to replace structural layout assets."}, 
            status=status.HTTP_403_FORBIDDEN
        )

    old_serial = request.data.get('old_serial_number')
    new_serial = request.data.get('new_serial_number')
    notes = request.data.get('notes', 'Swapped via structural hardware replacement desk.')
    it_technician = request.user if request.user.is_authenticated else None

    if not old_serial or not new_serial:
        return Response({"error": "Both old and new serial numbers are mandatory."}, status=status.HTTP_400_BAD_REQUEST)

    try:
        with transaction.atomic():
            old_asset = BaseAsset.objects.get(serial_number=old_serial)
            new_asset = BaseAsset.objects.get(serial_number=new_serial)

            # 1️⃣ التحقق من أن الجهاز الجديد متاح بالمخزن
            if new_asset.status != 'in_stock':
                return Response({"error": f"Target replacement asset {new_serial} is not in stock"}, status=status.HTTP_400_BAD_REQUEST)

            # 2️⃣ جلب العهدة النشطة الخاصة بالمقر (باستخدام الحقل العكسي المتاح لديك للأصل)
            active_custody = old_asset.custody_history.filter(action_type='issue', return_date__isnull=True).first()
            if not active_custody:
                return Response({"error": f"No active custody trace available for asset {old_serial}"}, status=status.HTTP_400_BAD_REQUEST)

            # تفتيش أمني: للتأكد من أن هذه عهدة مكانية تابعة لهيكل وليست عهدة شخصية لموظف
            if not active_custody.branch_structure:
                return Response({"error": f"Asset {old_serial} is assigned to an employee. Please use the employee replacement endpoint instead."}, status=status.HTTP_400_BAD_REQUEST)

            current_date = timezone.now().date()

            # 3️⃣ إغلاق العهدة القديمة
            active_custody.return_date = current_date
            active_custody.notes = f"Closed: Swapped with asset S/N: {new_serial}. Details: {notes}"
            active_custody.save()

            # 4️⃣ تسجيل حركة إرجاع (return) للجهاز القديم بدون موظف (مع ربط الهيكل)
            ConsumerCustody.objects.create(
                asset=old_asset,
                employee=None,
                branch_structure=active_custody.branch_structure,
                action_type='return',
                assignment_date=current_date,
                assigned_by=it_technician,
                notes=f"Returned automatically due to replacement with asset S/N: {new_serial}"
            )
            
            # تحويل حظر الجهاز القديم للصيانة
            old_asset.status = 'maintenance'
            old_asset.save()

            # 5️⃣ تسجيل حركة صرف (issue) جديدة للجهاز البديل ونقل الـ branch_structure إليه تلقائياً
            ConsumerCustody.objects.create(
                asset=new_asset,
                employee=None,
                branch_structure=active_custody.branch_structure,  # 🌟 توريث المقر تلقائياً هنا
                action_type='issue',
                assignment_date=current_date,
                assigned_by=it_technician,
                notes=f"Issued automatically to replace asset S/N: {old_serial}"
            )

            # تحويل حالة الجهاز البديل إلى مصروف
            new_asset.status = 'assigned'
            new_asset.save()

        return Response({"message": "Structural hardware replacement log committed successfully."}, status=status.HTTP_200_OK)

    except BaseAsset.DoesNotExist:
        return Response({"error": "Failed to map requested serial numbers to existing objects."}, status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def get_asset_history(request, serial_number):
    """
    API view to fetch the tracking log history for a SPECIFIC asset by its serial number.
    Includes maintenance, repaired status logs, and asset current status columns.
    """
    if not request.user.has_perm('custody.view_consumercustody'):
        return Response(
            {"error": "You do not have permission to view asset history logs."}, 
            status=status.HTTP_403_FORBIDDEN
        )

    try:
        history = ConsumerCustody.objects.select_related(
            'asset', 
            'asset__category', 
            'asset__computerasset', 
            'employee',
            'employee__branch_structure',
            'branch_structure',
            'branch_structure__branch',
            'branch_structure__sector',
            'branch_structure__department',
            'assigned_by'
        ).filter(asset__serial_number=serial_number).order_by('-created_at')

        report = []
        for log in history:
            emp = log.employee
            asset = log.asset
            cat = asset.category if asset else None
            
            struct = log.branch_structure or (emp.branch_structure if emp else None)
            
            branch_name = None
            if struct and getattr(struct, 'branch', None):
                branch_name = getattr(struct.branch, 'name_en', None) or getattr(struct.branch, 'branch_name', None) or str(struct.branch)
                
            sector_name = None
            if struct and getattr(struct, 'sector', None):
                sector_name = getattr(struct.sector, 'sector_name', None) or getattr(struct.sector, 'name', None) or str(struct.sector)
                
            department_name = None
            if struct and getattr(struct, 'department', None):
                department_name = getattr(struct.department, 'name', None) or str(struct.department)

            asset_data = {
                "asset_code": getattr(asset, 'asset_code', None) if asset else None,
                "current_status": getattr(asset, 'status', None) if asset else None,
                "current_status_display": asset.get_status_display() if asset and hasattr(asset, 'get_status_display') else getattr(asset, 'status', None),
                "category_name_en": cat.name_en if cat else None,
                "category_name_ar": cat.name_ar if cat else None,
                "brand": asset.brand if asset else None,
                "model_or_pn": asset.model_or_pn if asset else None,
                "serial_number": asset.serial_number if asset else None,
            }

            if cat and cat.name_en.lower() in ['computer', 'pc', 'laptop']:
                comp_specs = getattr(asset, 'computerasset', None)
                if comp_specs:
                    asset_data["specs"] = {
                        "processor": getattr(comp_specs, 'processor', None),
                        "ram": getattr(comp_specs, 'ram', None),
                        "storage": getattr(comp_specs, 'storage', None),
                        "os": getattr(comp_specs, 'os', None),
                    }

            report.append({
                "custody_id": log.id,
                "action_type": log.action_type,
                "action_display": log.get_action_type_display() if hasattr(log, 'get_action_type_display') else log.action_type,
                "action_date": log.assignment_date,
                "return_date": getattr(log, 'return_date', None),
                
                "assignment_target": {
                    "type": "employee" if emp else "structure",
                    "structure_id": struct.id if struct else None,
                    "branch_name": branch_name,
                    "sector_name": sector_name,
                    "department_name": department_name,
                    "employee_details": {
                        "employee_code": emp.employee_code,
                        "name_ar": emp.name_ar,
                        "name_en": emp.name_en,
                    } if emp else None
                },
                
                "asset": asset_data,
                "notes": log.notes,
                "operator": log.assigned_by.username if log.assigned_by else "System"
            })

        return Response(report, status=status.HTTP_200_OK)

    except Exception as e:
        return Response(
            {"error": str(e)},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )
@api_view(['GET'])
@permission_classes([IsAuthenticated])
def get_global_custody_history(request):
    """
    API view to fetch the last 10 tracking log records for assets and consumers.
    """
    # 🔒 Authorization Check
    if not request.user.has_perm('custody.view_consumercustody'):
        return Response(
            {"error": "You do not have permission to view global custody history."}, 
            status=status.HTTP_403_FORBIDDEN
        )

    try:
        # Optional limit param, defaulting to 10
        try:
            limit = int(request.query_params.get('limit', 10))
            if limit <= 0:
                limit = 10
        except (ValueError, TypeError):
            limit = 10

        queryset = ConsumerCustody.objects.select_related(
            'asset', 
            'asset__category', 
            'employee__branch_structure', 
            'branch_structure',  
            'assigned_by'
        )

        # Optional filter if you only want assignment logs (e.g. ?assignments_only=true)
        if request.query_params.get('assignments_only', '').lower() == 'true':
            queryset = queryset.filter(action_type__iexact='assign')

        # Slice [:limit] at the DB level so only the last 10 records are fetched
        global_history = queryset.order_by('-created_at')[:limit]

        report = []
        for log in global_history:
            emp = log.employee
            asset = log.asset
            cat = asset.category if asset else None
            
            # Resolve the active operational structural tier
            struct = log.branch_structure if log.branch_structure else (emp.branch_structure if emp else None)
            
            # Safe extraction for Branch Name
            branch_name = None
            if struct and getattr(struct, 'branch', None):
                branch_name = (
                    getattr(struct.branch, 'name_en', None) or 
                    getattr(struct.branch, 'branch_name', None) or 
                    getattr(struct.branch, 'name', None) or 
                    str(struct.branch)
                )
            sector_name = None
            if struct and getattr(struct, 'sector', None):
                sector_name = (
                    getattr(struct.sector, 'name', None) or 
                    getattr(struct.sector, 'sector_name', None) or 
                    str(struct.sector)
                )
            # Safe extraction for Department Name
            department_name = None
            if struct and getattr(struct, 'department', None):
                department_name = (
                    getattr(struct.department, 'name', None) or 
                    getattr(struct.department, 'department_name', None) or 
                    str(struct.department)
                )

            # Determine the dynamic display string and type details
            if emp:
                assigned_to_display = (
                    getattr(emp, 'name_en', None) or 
                    getattr(emp, 'name_ar', None) or 
                    f"Emp Code: {emp.employee_code}"
                )
                assignment_type = "employee"
            else:
                assigned_to_display = branch_name or "Unknown Location"
                assignment_type = "structure"

            # Building the flat/clean payload for the frontend table
            report.append({
                "custody_id": log.id,
                "action_type": log.action_type,
                "action_display": log.get_action_type_display() if hasattr(log, 'get_action_type_display') else log.action_type,
                
                # Core Timeline Dates from custody_consumercustody
                "assignment_date": log.assignment_date,
                "return_date": log.return_date,
                "created_at": log.created_at,
                "updated_at": log.updated_at,
                
                # Core Asset Details
                "brand": asset.brand if asset else None,
                "model_or_pn": asset.model_or_pn if asset else None,
                "serial_number": asset.serial_number if asset else None,
                
                # Assignment Mapping Details
                "assignment_type": assignment_type,
                "assigned_to": assigned_to_display, 
                "employee_name_en": emp.name_en if emp else None,
                "employee_name_ar": emp.name_ar if emp else None,
                "employee_code": emp.employee_code if emp else None,
                
                # Comprehensive target metadata structure 
                "assignment_target": {
                    "type": assignment_type,
                    "structure_id": struct.id if struct else None,
                    "branch_name": branch_name,
                    "sector_name": sector_name,
                    "department_name": department_name,
                    "employee_details": {
                        "employee_code": emp.employee_code,
                        "name_ar": emp.name_ar,
                        "name_en": emp.name_en,
                    } if emp else None
                },
                
                "asset_details": {
                    "id": asset.asset_code if asset else None,
                    "asset_code": asset.asset_code if asset else None,
                    "category_name_en": cat.name_en if cat else None,
                    "category_name_ar": cat.name_ar if cat else None,
                },
                
                "notes": log.notes,
                "operator": log.assigned_by.username if log.assigned_by else "System"
            })

        return Response(report, status=status.HTTP_200_OK)

    except Exception as e:
        return Response(
            {"error": str(e)},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )
    
from rest_framework.pagination import PageNumberPagination
from django.db.models import Q

class ActiveAssignmentPagination(PageNumberPagination):
    page_size = 20
    page_size_query_param = 'page_size'
    max_page_size = 200

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def get_all_active_assignments(request):
    if not request.user.has_perm('custody.view_consumercustody'):
        return Response(
            {"error": "You do not have permission to view active assignments."},
            status=status.HTTP_403_FORBIDDEN
        )

    try:
        # 1. Join all related tables in ONE SQL query (fixes N+1 queries)
        qs = ConsumerCustody.objects.filter(
            action_type='issue',
            return_date__isnull=True
        ).select_related(
            'asset',
            'asset__category',
            'asset__computerasset',
            'employee',
            'employee__branch_structure__branch',
            'employee__branch_structure__sector',
            'employee__branch_structure__department',
            'branch_structure__branch',
            'branch_structure__sector',
            'branch_structure__department',
        ).order_by('-assignment_date', '-id')

        # 2. Server-side filters so callers don't download the whole table
        search = request.query_params.get('search', '').strip()
        if search:
            qs = qs.filter(
                Q(asset__brand__icontains=search) |
                Q(asset__model_or_pn__icontains=search) |
                Q(asset__serial_number__icontains=search) |
                Q(asset__asset_code__icontains=search) |
                Q(employee__name_en__icontains=search) |
                Q(employee__name_ar__icontains=search) |
                Q(employee__employee_code__icontains=search) |
                Q(employee__branch_structure__branch__name_en__icontains=search) |
                Q(branch_structure__branch__name_en__icontains=search)
            )

        assignment_type = request.query_params.get('assignment_type', '').strip().lower()
        if assignment_type == 'employee':
            qs = qs.filter(employee__isnull=False)
        elif assignment_type == 'structure':
            qs = qs.filter(employee__isnull=True)

        branch = request.query_params.get('branch', '').strip()
        if branch:
            qs = qs.filter(
                Q(employee__branch_structure__branch__name_en__iexact=branch) |
                Q(branch_structure__branch__name_en__iexact=branch)
            )

        employee_code = request.query_params.get('employee_code', '').strip()
        if employee_code:
            qs = qs.filter(employee__employee_code=employee_code)

        serial = request.query_params.get('serial', '').strip()
        if serial:
            qs = qs.filter(asset__serial_number=serial)

        asset_code = request.query_params.get('asset_code', '').strip()
        if asset_code:
            qs = qs.filter(asset__asset_code=asset_code)

        # 3. Paginate if ?page= is passed (keeps backward compatibility if omitted)
        paginator = ActiveAssignmentPagination()
        if 'page' in request.query_params:
            page_qs = paginator.paginate_queryset(qs, request)
            items = page_qs
            is_paginated = True
        else:
            items = qs
            is_paginated = False

        # Distinct branches for dropdowns when paginated
        branches = list(
            ConsumerCustody.objects.filter(action_type='issue', return_date__isnull=True)
            .exclude(employee__branch_structure__branch__name_en__isnull=True)
            .values_list('employee__branch_structure__branch__name_en', flat=True)
            .distinct()
            .order_by('employee__branch_structure__branch__name_en')
        )

        data = []
        for custody in items:
            emp = custody.employee
            asset = custody.asset
            struct = getattr(emp, 'branch_structure', None) if emp else getattr(custody, 'branch_structure', None)

            branch_name = getattr(getattr(struct, 'branch', None), 'name_en', None) if struct else None
            sector_name = getattr(getattr(struct, 'sector', None), 'sector_name', None) if struct else None
            department_name = getattr(getattr(struct, 'department', None), 'name_en', None) if struct else None

            asset_specs = {}
            comp_subclass = getattr(asset, 'computerasset', None) if asset else None
            if comp_subclass:
                asset_specs = {
                    "pc_type": comp_subclass.pc_type,
                    "processor": comp_subclass.processor,
                    "memory_ram": comp_subclass.memory_ram,
                    "hard_disk": comp_subclass.hard_disk,
                    "bag_brand": comp_subclass.bag_brand,
                    "bag_model_or_description": comp_subclass.bag_model_or_description,
                }

            cat_obj = getattr(asset, 'category', None) if asset else None
            category_name = getattr(cat_obj, 'name_en', None) or getattr(cat_obj, 'name', None)

            data.append({
                "assignment_id": custody.id,
                "assignment_date": custody.assignment_date,
                "notes": custody.notes,
                "employee": {
                    "employee_code": emp.employee_code if emp else None,
                    "name_en": emp.name_en if emp else None,
                    "name_ar": emp.name_ar if emp else None,
                    "branch": branch_name,
                    "sector": sector_name,
                    "department": department_name,
                    "assignment_type": "employee" if emp else "structure",
                },
                "asset": {
                    "id": asset.asset_code if asset else None,
                    "asset_code": asset.asset_code if asset else None,
                    "serial_number": asset.serial_number if asset else None,
                    "brand": asset.brand if asset else None,
                    "model_or_pn": asset.model_or_pn if asset else None,
                    "status": asset.status if asset else None,
                    "category": category_name,
                    "specs": asset_specs,
                },
            })

        if is_paginated:
            resp = paginator.get_paginated_response(data)
            resp.data['branches'] = branches
            return resp

        return Response(data, status=status.HTTP_200_OK)

    except Exception as e:
        return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def get_assigned_assets_count(request):
    """
    API view to return the total number of currently assigned hardware assets.
    Matches the business logic of active assignments (issued and not yet returned).
    """
    # 🔒 Authorization Check
    if not request.user.has_perm('custody.view_consumercustody'):
        return Response(
            {"error": "You do not have permission to view assignment stats."}, 
            status=status.HTTP_403_FORBIDDEN
        )

    try:
        # 🚀 Extremely fast because it executes a single SELECT COUNT(*) query
        assigned_count = ConsumerCustody.objects.filter(
            action_type='issue',
            return_date__isnull=True
        ).count()

        return Response(
            {
                "status": "success",
                "assigned_assets_count": assigned_count
            }, 
            status=status.HTTP_200_OK
        )

    except Exception as e:
        return Response(
            {"error": str(e)},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )
        
        
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework import status
from rest_framework.pagination import PageNumberPagination
from django.db.models import Q

from .models import ConsumerCustody

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def get_filtered_and_searched_assets_in_custody(request):
    """
    Function-based API view supporting global free-text search, multi-field dropdown 
    filtering, category-specific spec resolution, and optional unpaginated exports via `?all=true`.
    Uses subqueries to strictly evaluate the latest custody record per asset.
    """
    if not request.user.has_perm('custody.view_consumercustody'):
        return Response(
            {"error": "You do not have permission to view assignments."}, 
            status=status.HTTP_403_FORBIDDEN
        )

    # 1. Query Parameters Extraction
    category_name = request.query_params.get('name', None)
    search_query = request.query_params.get('search', None)
    export_all = request.query_params.get('all', 'false').lower() == 'true'

    filter_brand = request.query_params.get('brand', None)
    filter_pc_type = request.query_params.get('pc_type', None)
    
    filter_branch = request.query_params.get('branch', None)
    filter_branch_id = request.query_params.get('branch_id', None)
    
    filter_sector = request.query_params.get('sector', None)
    filter_sector_id = request.query_params.get('sector_id', None)
    
    filter_department = request.query_params.get('department', None)
    filter_dept_id = request.query_params.get('department_id', None)

    try:
        # 🌟 Subquery to fetch the ID of the single LATEST custody log for each asset
        latest_custody_subquery = ConsumerCustody.objects.filter(
            asset_id=OuterRef('asset_id')
        ).order_by('-id').values('id')[:1]

        # 🌟 Base Queryset: Fetch ONLY logs that are the latest record AND action_type is 'issue', 'maintenance', or 'received'
        active_assignments = ConsumerCustody.objects.filter(
            id=Subquery(latest_custody_subquery),
            action_type__in=['issue', 'maintenance', 'received'],
            return_date__isnull=True,
            asset__status__in=['assigned', 'maintenance', 'received']  # Ensures returned/in_stock assets do not appear
        ).select_related(
            'asset__category', 
            'asset__computerasset',
            'asset__monitorasset',
            'asset__printerasset',
            'asset__tabletasset',
            'employee__branch_structure',
            'branch_structure',
            'branch_structure__branch',
            'branch_structure__sector',
            'branch_structure__department',
            'employee__branch_structure__branch',
            'employee__branch_structure__sector',
            'employee__branch_structure__department'
        )

        # 2. Category Filter
        if category_name and category_name.strip():
            cat_val = category_name.strip()
            active_assignments = active_assignments.filter(
                Q(asset__category__name_en__icontains=cat_val) | 
                Q(asset__category__name_ar__icontains=cat_val)
            )

        # 3. Structured Dropdown Filters
        if filter_brand and filter_brand.strip():
            active_assignments = active_assignments.filter(asset__brand__iexact=filter_brand.strip())

        if filter_pc_type and filter_pc_type.strip():
            active_assignments = active_assignments.filter(asset__computerasset__pc_type__iexact=filter_pc_type.strip())

        # Branch Filtering
        if filter_branch_id and str(filter_branch_id).isdigit():
            b_id = int(filter_branch_id)
            active_assignments = active_assignments.filter(
                Q(branch_structure__branch_id=b_id) |
                Q(employee__branch_structure__branch_id=b_id)
            )
        elif filter_branch and filter_branch.strip():
            b_val = filter_branch.strip()
            if b_val.isdigit():
                active_assignments = active_assignments.filter(
                    Q(branch_structure__branch_id=int(b_val)) |
                    Q(employee__branch_structure__branch_id=int(b_val))
                )
            else:
                active_assignments = active_assignments.filter(
                    Q(branch_structure__branch__name_en__icontains=b_val) |
                    Q(branch_structure__branch__name_ar__icontains=b_val) |
                    Q(employee__branch_structure__branch__name_en__icontains=b_val) |
                    Q(employee__branch_structure__branch__name_ar__icontains=b_val)
                )

        # Sector Filtering
        if filter_sector_id and str(filter_sector_id).isdigit():
            s_id = int(filter_sector_id)
            active_assignments = active_assignments.filter(
                Q(branch_structure__sector_id=s_id) |
                Q(employee__branch_structure__sector_id=s_id)
            )
        elif filter_sector and filter_sector.strip():
            s_val = filter_sector.strip()
            if s_val.isdigit():
                active_assignments = active_assignments.filter(
                    Q(branch_structure__sector_id=int(s_val)) |
                    Q(employee__branch_structure__sector_id=int(s_val))
                )
            else:
                active_assignments = active_assignments.filter(
                    Q(branch_structure__sector__sector_name__icontains=s_val) |
                    Q(branch_structure__sector__name_en__icontains=s_val) |
                    Q(employee__branch_structure__sector__sector_name__icontains=s_val) |
                    Q(employee__branch_structure__sector__name_en__icontains=s_val)
                )

        # Department Filtering
        if filter_dept_id and str(filter_dept_id).isdigit():
            d_id = int(filter_dept_id)
            active_assignments = active_assignments.filter(
                Q(branch_structure__department_id=d_id) |
                Q(employee__branch_structure__department_id=d_id)
            )
        elif filter_department and filter_department.strip():
            d_val = filter_department.strip()
            if d_val.isdigit():
                active_assignments = active_assignments.filter(
                    Q(branch_structure__department_id=int(d_val)) |
                    Q(employee__branch_structure__department_id=int(d_val))
                )
            else:
                active_assignments = active_assignments.filter(
                    Q(branch_structure__department__name__icontains=d_val) |
                    Q(branch_structure__department__name_en__icontains=d_val) |
                    Q(employee__branch_structure__department__name__icontains=d_val) |
                    Q(employee__branch_structure__department__name_en__icontains=d_val)
                )

        # 4. Global Search Filter
        if search_query and search_query.strip():
            term = search_query.strip()
            
            search_conditions = Q(
                Q(asset__serial_number__icontains=term) |
                Q(asset__brand__icontains=term) |
                Q(asset__model_or_pn__icontains=term) |
                Q(employee__employee_code__icontains=term) |
                Q(employee__name_en__icontains=term) |
                Q(employee__name_ar__icontains=term) |
                Q(branch_structure__branch__name_en__icontains=term) |
                Q(branch_structure__branch__name_ar__icontains=term) |
                Q(employee__branch_structure__branch__name_en__icontains=term) |
                Q(employee__branch_structure__branch__name_ar__icontains=term) |
                Q(asset__computerasset__processor__icontains=term) |
                Q(asset__computerasset__memory_ram__icontains=term) |
                Q(asset__computerasset__hard_disk__icontains=term) |
                Q(asset__computerasset__pc_type__icontains=term) |
                Q(asset__printerasset__ip_address_eth__icontains=term)
            )

            if term.isdigit():
                search_conditions |= Q(asset__asset_code=int(term))
            else:
                search_conditions |= Q(asset__asset_code__icontains=term)

            active_assignments = active_assignments.filter(search_conditions)

        active_assignments = active_assignments.distinct().order_by('-assignment_date')

        # 5. Pagination vs Unpaginated Resolution
        is_filtered = any([
            search_query, filter_brand, filter_pc_type, 
            filter_branch, filter_branch_id, 
            filter_sector, filter_sector_id, 
            filter_department, filter_dept_id
        ])

        if export_all or is_filtered:
            target_assignments = active_assignments
            page = None
            paginator = None
        else:
            paginator = PageNumberPagination()
            page = paginator.paginate_queryset(active_assignments, request)
            target_assignments = page if page is not None else active_assignments

        # 6. Data Construction
        data = []
        for custody in target_assignments:
            emp = custody.employee
            asset = custody.asset
            cat = asset.category if asset else None

            struct = custody.branch_structure if custody.branch_structure else (emp.branch_structure if emp else None)

            branch_name = None
            if struct and getattr(struct, 'branch', None):
                b = struct.branch
                branch_name = getattr(b, 'name_en', None) or getattr(b, 'branch_name', None) or getattr(b, 'name_ar', None)

            sector_name = None
            if struct and getattr(struct, 'sector', None):
                s = struct.sector
                sector_name = getattr(s, 'sector_name', None) or getattr(s, 'name_en', None) or getattr(s, 'name', None)

            department_name = None
            if struct and getattr(struct, 'department', None):
                d = struct.department
                department_name = getattr(d, 'name', None) or getattr(d, 'name_en', None) or getattr(d, 'department_name', None)

            specs_dict = {}
            if asset:
                comp = getattr(asset, 'computerasset', None) or getattr(asset, 'computer', None)
                if comp:
                    specs_dict = {
                        "spec_type": "computer",
                        "pc_type": getattr(comp, 'pc_type', None),
                        "processor": getattr(comp, 'processor', None),
                        "ram": getattr(comp, 'memory_ram', None),
                        "hard_disk": getattr(comp, 'hard_disk', None),
                        
                        "bag_brand": getattr(comp, 'bag_brand', None),
                        "bag_model_or_description": getattr(comp, 'bag_model_or_description', None),
                        
                        "keyboard_brand": getattr(comp, 'keyboard_brand', None),
                        "keyboard_model": getattr(comp, 'keyboard_model', None),
                        "keyboard_serial": getattr(comp, 'keyboard_serial', None),
                        
                        "monitor_brand": getattr(comp, 'monitor_brand', None),
                        "monitor_inches": getattr(comp, 'monitor_inches', None),
                        "monitor_model": getattr(comp, 'monitor_model', None),
                        "monitor_serial": getattr(comp, 'monitor_serial', None),
                        
                        "mouse_brand": getattr(comp, 'mouse_brand', None),
                        "mouse_model": getattr(comp, 'mouse_model', None),
                        "mouse_serial": getattr(comp, 'mouse_serial', None),
                    }
                elif getattr(asset, 'printerasset', None) or getattr(asset, 'printer', None):
                    ptr = getattr(asset, 'printerasset', None) or getattr(asset, 'printer', None)
                    specs_dict = {
                        "spec_type": "printer",
                        "printer_type": getattr(ptr, 'printer_type', None),
                        "ip_address_eth": getattr(ptr, 'ip_address_eth', None),
                    }

            asset_data = {
                "id": asset.asset_code if asset else None,
                "asset_code": asset.asset_code if asset else None,
                "serial_number": asset.serial_number if asset else None,
                "brand": asset.brand if asset else None,
                "model_or_pn": asset.model_or_pn if asset else None,
                "status": getattr(asset, 'status', None) if asset else None,
                "category": {
                    "id": cat.id if cat else None,
                    "name_en": getattr(cat, 'name_en', None) if cat else None,
                    "name_ar": getattr(cat, 'name_ar', None) if cat else None,
                },
                "specs": specs_dict
            }

            data.append({
                "assignment_id": custody.id,
                "assignment_date": custody.assignment_date,
                "notes": custody.notes,
                "asset_id": asset.asset_code if asset else None,
                "employee": {
                    "employee_code": getattr(emp, 'employee_code', None) if emp else None,
                    "name_en": getattr(emp, 'name_en', None) if emp else None,
                    "name_ar": getattr(emp, 'name_ar', None) if emp else None,
                    "structure_id": struct.id if struct else None,
                    "assignment_type": "employee" if emp else "structure",
                    "branch_name": branch_name,
                    "sector_name": sector_name,
                    "department_name": department_name
                },
                "asset": asset_data
            })

        if page is not None and not export_all:
            return paginator.get_paginated_response(data)

        return Response(data, status=status.HTTP_200_OK)

    except Exception as e:
        return Response(
            {"error": str(e)},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )
    
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework import status
from rest_framework.pagination import PageNumberPagination
from django.db.models import Q

# Ensure ConsumerCustody is imported from your custody models
# from .models import ConsumerCustody

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def get_assigned_assets_by_category(request):
    """
    Function-based API view supporting standard pagination as well as 
    unpaginated export downloads via `?all=true`. Returns Category-specific specs.
    Safely references asset_code instead of non-existent asset.id attribute.
    """
    if not request.user.has_perm('custody.view_consumercustody'):
        return Response(
            {"error": "You do not have permission to view assignments by category."}, 
            status=status.HTTP_403_FORBIDDEN
        )

    category_name = request.query_params.get('name', None)
    export_all = request.query_params.get('all', 'false').lower() == 'true'

    if not category_name:
        return Response(
            {"error": "Please provide a 'name' parameter (e.g., ?name=Computer)"}, 
            status=status.HTTP_400_BAD_REQUEST
        )

    try:
        active_assignments = ConsumerCustody.objects.filter(
            action_type='issue',
            return_date__isnull=True
        ).select_related(
            'asset__category', 
            'asset__computerasset',
            'asset__monitorasset',
            'asset__printerasset',
            'asset__tabletasset',
            'employee__branch_structure',
            'branch_structure',
            'branch_structure__branch',
            'branch_structure__sector',
            'branch_structure__department',
            'employee__branch_structure__branch',
            'employee__branch_structure__sector',
            'employee__branch_structure__department'
        ).filter(
            Q(asset__category__name_en__icontains=category_name) | 
            Q(asset__category__name_ar__icontains=category_name)
        ).order_by('-assignment_date')

        # Handle unpaginated vs paginated dataset resolution
        if export_all:
            target_assignments = active_assignments
            page = None
        else:
            paginator = PageNumberPagination()
            page = paginator.paginate_queryset(active_assignments, request)
            target_assignments = page if page is not None else active_assignments

        data = []
        for custody in target_assignments:
            emp = custody.employee
            asset = custody.asset
            cat = asset.category if asset else None

            # Safe asset code extraction
            asset_code_val = getattr(asset, 'asset_code', None) if asset else None

            # Resolve structure
            struct = custody.branch_structure if custody.branch_structure else (emp.branch_structure if emp else None)

            # 1. Branch Name Mapping
            branch_name = None
            if struct and getattr(struct, 'branch', None):
                b = struct.branch
                branch_name = getattr(b, 'name_en', None) or getattr(b, 'branch_name', None) or getattr(b, 'name_ar', None)

            # 2. Sector Name Mapping
            sector_name = None
            if struct and getattr(struct, 'sector', None):
                s = struct.sector
                sector_name = getattr(s, 'sector_name', None) or getattr(s, 'name_en', None) or getattr(s, 'name', None)

            # 3. Department Name Mapping
            department_name = None
            if struct and getattr(struct, 'department', None):
                d = struct.department
                department_name = getattr(d, 'name', None) or getattr(d, 'name_en', None) or getattr(d, 'department_name', None)

            # Category-Specific Specs Extraction
            specs_dict = {}
            if asset:
                comp = getattr(asset, 'computerasset', None) or getattr(asset, 'computer', None)
                if comp:
                    specs_dict = {
                        "spec_type": "computer",
                        "pc_type": getattr(comp, 'pc_type', None),
                        "processor": getattr(comp, 'processor', None),
                        "ram": getattr(comp, 'memory_ram', None),
                        "hard_disk": getattr(comp, 'hard_disk', None),
                        "bag_brand": getattr(comp, 'bag_brand', None),
                        "bag_model_or_description": getattr(comp, 'bag_model_or_description', None),
                        "keyboard_brand": getattr(comp, 'keyboard_brand', None),
                        "keyboard_model": getattr(comp, 'keyboard_model', None),
                        "keyboard_serial": getattr(comp, 'keyboard_serial', None),
                        "monitor_brand": getattr(comp, 'monitor_brand', None),
                        "monitor_inches": getattr(comp, 'monitor_inches', None),
                        "monitor_model": getattr(comp, 'monitor_model', None),
                        "monitor_serial": getattr(comp, 'monitor_serial', None),
                        "mouse_brand": getattr(comp, 'mouse_brand', None),
                        "mouse_model": getattr(comp, 'mouse_model', None),
                        "mouse_serial": getattr(comp, 'mouse_serial', None),
                    }
                elif getattr(asset, 'monitorasset', None) or getattr(asset, 'monitor', None):
                    mon = getattr(asset, 'monitorasset', None) or getattr(asset, 'monitor', None)
                    specs_dict = {
                        "spec_type": "monitor",
                        "inches": getattr(mon, 'inches', None),
                        "is_meeting_room_tv": getattr(mon, 'is_meeting_room_tv', None),
                        "is_curved": getattr(mon, 'is_curved', None),
                        "color": getattr(mon, 'color', None),
                        "location_details": getattr(mon, 'location_details', None),
                        "part_number": getattr(mon, 'part_number', None),
                    }
                elif getattr(asset, 'printerasset', None) or getattr(asset, 'printer', None):
                    ptr = getattr(asset, 'printerasset', None) or getattr(asset, 'printer', None)
                    specs_dict = {
                        "spec_type": "printer",
                        "printer_type": getattr(ptr, 'printer_type', None),
                        "connection_type": getattr(ptr, 'connection_type', None),
                        "active_connection": getattr(ptr, 'active_connection', None),
                        "cartridge_color": getattr(ptr, 'cartridge_color', None),
                        "cartridge_number": getattr(ptr, 'cartridge_number', None),
                        "ink_details": getattr(ptr, 'ink_details', None),
                        "ip_address_eth": getattr(ptr, 'ip_address_eth', None),
                        "mac_address_eth": getattr(ptr, 'mac_address_eth', None),
                        "mac_address_wifi": getattr(ptr, 'mac_address_wifi', None),
                        "multifunctions": getattr(ptr, 'multifunctions', None),
                        "printer_color": getattr(ptr, 'printer_color', None),
                        "technology": getattr(ptr, 'technology', None),
                    }
                elif getattr(asset, 'tabletasset', None) or getattr(asset, 'tablet', None):
                    tab = getattr(asset, 'tabletasset', None) or getattr(asset, 'tablet', None)
                    specs_dict = {
                        "spec_type": "tablet",
                        "device_item_type": getattr(tab, 'device_item_type', None),
                        "storage_ram": getattr(tab, 'storage_ram', None),
                        "screen_color_specs": getattr(tab, 'screen_color_specs', None),
                    }

            asset_data = {
                "id": asset_code_val,
                "asset_code": asset_code_val,
                "serial_number": asset.serial_number if asset else None,
                "brand": asset.brand if asset else None,
                "model_or_pn": asset.model_or_pn if asset else None,
                "status": getattr(asset, 'status', None) if asset else None,
                "category": {
                    "id": cat.id if cat else None,
                    "name_en": getattr(cat, 'name_en', None) if cat else None,
                    "name_ar": getattr(cat, 'name_ar', None) if cat else None,
                },
                "specs": specs_dict
            }

            data.append({
                "assignment_id": custody.id,
                "assignment_date": custody.assignment_date,
                "notes": custody.notes,
                "asset_id": asset_code_val,
                "employee": {
                    "employee_code": getattr(emp, 'employee_code', None) if emp else None,
                    "name_en": getattr(emp, 'name_en', None) if emp else None,
                    "name_ar": getattr(emp, 'name_ar', None) if emp else None,
                    "structure_id": struct.id if struct else None,
                    "assignment_type": "employee" if emp else "structure",
                    "branch_name": branch_name,
                    "sector_name": sector_name,
                    "department_name": department_name
                },
                "asset": asset_data
            })

        if page is not None and not export_all:
            return paginator.get_paginated_response(data)

        return Response(data, status=status.HTTP_200_OK)

    except Exception as e:
        return Response(
            {"error": str(e)},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )
        
        
                
@api_view(['GET'])
@permission_classes([IsAuthenticated])
def get_custody_by_serial(request, serial_number):
    """
    Looks up custody details using serial_number, asset_code, or primary key.
    Supports both live employee custody and structural branch assignments.
    """
    if not request.user.has_perm('custody.view_consumercustody'):
        return Response(
            {"error": "You do not have permission to view custody entries."}, 
            status=status.HTTP_403_FORBIDDEN
        )

    # 1️⃣ Support lookup by serial_number OR asset_code OR Primary Key (pk)
    try:
        asset = BaseAsset.objects.select_related('category').get(
            Q(serial_number=serial_number) | 
            Q(asset_code=serial_number) | 
            Q(pk=serial_number if serial_number.isdigit() else None)
        )
    except BaseAsset.DoesNotExist:
        return Response(
            {"error": f"Device with identifier '{serial_number}' not found."}, 
            status=status.HTTP_404_NOT_FOUND
        )

    # 2️⃣ Fetch active custody safely without invalid select_related fields
    active_custody = ConsumerCustody.objects.select_related(
        'employee',
        'asset'
    ).filter(
        asset=asset,
        action_type='issue',
        return_date__isnull=True
    ).order_by('-created_at').first()

    device_details = {
        "asset_code": asset.asset_code,
        "serial_number": asset.serial_number,
        "brand": asset.brand,
        "model_or_pn": asset.model_or_pn,
        "status": asset.status,
        "category_name": asset.category.name_en if asset.category else None
    }

    # 3️⃣ Return early if asset is in stock
    if not active_custody or not active_custody.employee:
        return Response({
            "message": "Device exists and is currently available in stock.",
            "custody_status": "in_stock",
            "device_details": device_details
        }, status=status.HTTP_200_OK)

    # 4️⃣ Safely derive location metadata from employee
    emp = active_custody.employee
    struct = getattr(emp, 'branch_structure', None) or getattr(emp, 'branch', None)

    branch_name = None
    sector_name = None
    department_name = None

    if struct:
        branch_obj = getattr(struct, 'branch', struct)
        branch_name = getattr(branch_obj, 'name_en', None) or getattr(branch_obj, 'name', None) or str(branch_obj)

        sector_obj = getattr(struct, 'sector', None)
        if sector_obj:
            sector_name = getattr(sector_obj, 'sector_name', None) or getattr(sector_obj, 'name', None) or str(sector_obj)

        dept_obj = getattr(struct, 'department', None)
        if dept_obj:
            department_name = getattr(dept_obj, 'name', None) or str(dept_obj)

    # 5️⃣ Build output response
    return Response({
        "message": "Device is currently deployed.",
        "custody_status": "assigned",
        "assignment_details": {
            "custody_id": active_custody.id,
            "assignment_date": active_custody.assignment_date,
            "assignment_type": "employee",
            "notes": active_custody.notes,
            "location": {
                "structure_id": getattr(struct, 'id', None),
                "branch_name": branch_name,
                "sector_name": sector_name,
                "department_name": department_name,
            },
            "employee_details": {
                "employee_code": emp.employee_code,
                "name_en": emp.name_en,
                "name_ar": emp.name_ar,
            }
        },
        "device_details": device_details
    }, status=status.HTTP_200_OK)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def get_assigned_assets_by_category_all(request):
    """
    Function-based API view:
    - Supports global search (`search`) across assets, employees, specs, and structures.
    - Supports explicit dropdown filters via string names or numeric IDs (brand, pc_type, branch/branch_id, sector/sector_id, department/department_id).
    - Disables pagination if `search` or any dropdown filter is active.
    """
    if not request.user.has_perm('custody.view_consumercustody'):
        return Response(
            {"error": "You do not have permission to view assignments by category."}, 
            status=status.HTTP_403_FORBIDDEN
        )

    category_name = request.query_params.get('name', None)
    search_query = request.query_params.get('search', None)
    
    # Dropdown Filter Parameters
    filter_brand = request.query_params.get('brand', None)
    filter_pc_type = request.query_params.get('pc_type', None)
    
    # Support both String names & Numeric IDs
    filter_branch = request.query_params.get('branch', None)
    filter_branch_id = request.query_params.get('branch_id', None)
    
    filter_sector = request.query_params.get('sector', None)
    filter_sector_id = request.query_params.get('sector_id', None)
    
    filter_department = request.query_params.get('department', None)
    filter_dept_id = request.query_params.get('department_id', None)
    
    if not category_name:
        return Response(
            {"error": "Please provide a 'name' parameter (e.g., ?name=pc)"}, 
            status=status.HTTP_400_BAD_REQUEST
        )

    try:
        active_assignments = ConsumerCustody.objects.filter(
            action_type='issue',
            return_date__isnull=True
        ).select_related(
            'asset__category', 
            'asset__computerasset',  
            'employee__branch_structure',
            'branch_structure',
            'branch_structure__branch',
            'branch_structure__sector',
            'branch_structure__department',
            'employee__branch_structure__branch',
            'employee__branch_structure__sector',
            'employee__branch_structure__department'
        ).filter(
            Q(asset__category__name_en__icontains=category_name) | 
            Q(asset__category__name_ar__icontains=category_name)
        )

        # 🎯 1. Structured Dropdown Filters

        # Brand Filter
        if filter_brand and filter_brand.strip():
            active_assignments = active_assignments.filter(asset__brand__iexact=filter_brand.strip())

        # PC Type Filter
        if filter_pc_type and filter_pc_type.strip():
            active_assignments = active_assignments.filter(asset__computerasset__pc_type__iexact=filter_pc_type.strip())

        # Branch Filter (Handles IDs & String Names safely)
        if filter_branch_id and str(filter_branch_id).isdigit():
            b_id = int(filter_branch_id)
            active_assignments = active_assignments.filter(
                Q(branch_structure__branch_id=b_id) |
                Q(employee__branch_structure__branch_id=b_id)
            )
        elif filter_branch and filter_branch.strip():
            b_val = filter_branch.strip()
            if b_val.isdigit():
                active_assignments = active_assignments.filter(
                    Q(branch_structure__branch_id=int(b_val)) |
                    Q(employee__branch_structure__branch_id=int(b_val))
                )
            else:
                active_assignments = active_assignments.filter(
                    Q(branch_structure__branch__name_en__icontains=b_val) |
                    Q(branch_structure__branch__name_ar__icontains=b_val) |
                    Q(employee__branch_structure__branch__name_en__icontains=b_val) |
                    Q(employee__branch_structure__branch__name_ar__icontains=b_val)
                )

        # Sector Filter (Handles IDs & String Names safely)
        if filter_sector_id and str(filter_sector_id).isdigit():
            s_id = int(filter_sector_id)
            active_assignments = active_assignments.filter(
                Q(branch_structure__sector_id=s_id) |
                Q(employee__branch_structure__sector_id=s_id)
            )
        elif filter_sector and filter_sector.strip():
            s_val = filter_sector.strip()
            if s_val.isdigit():
                active_assignments = active_assignments.filter(
                    Q(branch_structure__sector_id=int(s_val)) |
                    Q(employee__branch_structure__sector_id=int(s_val))
                )
            else:
                active_assignments = active_assignments.filter(
                    Q(branch_structure__sector__name_en__icontains=s_val) |
                    Q(branch_structure__sector__name_ar__icontains=s_val) |
                    Q(employee__branch_structure__sector__name_en__icontains=s_val) |
                    Q(employee__branch_structure__sector__name_ar__icontains=s_val)
                )

        # Department Filter (Handles IDs & String Names safely)
        if filter_dept_id and str(filter_dept_id).isdigit():
            d_id = int(filter_dept_id)
            active_assignments = active_assignments.filter(
                Q(branch_structure__department_id=d_id) |
                Q(employee__branch_structure__department_id=d_id)
            )
        elif filter_department and filter_department.strip():
            d_val = filter_department.strip()
            if d_val.isdigit():
                active_assignments = active_assignments.filter(
                    Q(branch_structure__department_id=int(d_val)) |
                    Q(employee__branch_structure__department_id=int(d_val))
                )
            else:
                active_assignments = active_assignments.filter(
                    Q(branch_structure__department__name_en__icontains=d_val) |
                    Q(branch_structure__department__name_ar__icontains=d_val) |
                    Q(employee__branch_structure__department__name_en__icontains=d_val) |
                    Q(employee__branch_structure__department__name_ar__icontains=d_val)
                )

        # 🔍 2. Free-text Search Filter
        if search_query and search_query.strip():
            search_term = search_query.strip()
            active_assignments = active_assignments.filter(
                Q(asset__serial_number__icontains=search_term) |
                Q(asset__brand__icontains=search_term) |
                Q(asset__model_or_pn__icontains=search_term) |
                Q(employee__employee_code__icontains=search_term) |
                Q(employee__name_en__icontains=search_term) |
                Q(employee__name_ar__icontains=search_term) |
                Q(branch_structure__branch__name_en__icontains=search_term) |
                Q(branch_structure__branch__name_ar__icontains=search_term) |
                Q(employee__branch_structure__branch__name_en__icontains=search_term) |
                Q(employee__branch_structure__branch__name_ar__icontains=search_term) |
                Q(asset__computerasset__processor__icontains=search_term) |
                Q(asset__computerasset__memory_ram__icontains=search_term) |
                Q(asset__computerasset__hard_disk__icontains=search_term) |
                Q(asset__computerasset__pc_type__icontains=search_term)
            )

        active_assignments = active_assignments.distinct().order_by('-assignment_date')

        # 🌐 3. Pagination Logic (Only paginate if NO search and NO filters are active)
        is_filtered = any([
            search_query, 
            filter_brand, 
            filter_pc_type, 
            filter_branch,
            filter_branch_id,
            filter_sector,
            filter_sector_id,
            filter_department,
            filter_dept_id
        ])

        page = None
        paginator = None

        if not is_filtered:
            paginator = PageNumberPagination()
            page = paginator.paginate_queryset(active_assignments, request)

        target_assignments = page if page is not None else active_assignments

        # 📦 4. Response Data Serialization
        data = []
        for custody in target_assignments:
            emp = custody.employee
            asset = custody.asset
            cat = asset.category if asset else None
            
            struct = custody.branch_structure if custody.branch_structure else (emp.branch_structure if emp else None)

            branch_name = None
            if struct and getattr(struct, 'branch', None):
                branch_name = (
                    getattr(struct.branch, 'name_en', None) or 
                    getattr(struct.branch, 'branch_name', None) or 
                    getattr(struct.branch, 'name', None) or 
                    str(struct.branch)
                )

            sector_name = None
            if struct and getattr(struct, 'sector', None):
                sector_name = (
                    getattr(struct.sector, 'name_en', None) or 
                    getattr(struct.sector, 'sector_name', None) or 
                    getattr(struct.sector, 'name', None) or 
                    str(struct.sector)
                )

            department_name = None
            if struct and getattr(struct, 'department', None):
                department_name = (
                    getattr(struct.department, 'name_en', None) or 
                    getattr(struct.department, 'department_name', None) or 
                    getattr(struct.department, 'name', None) or 
                    str(struct.department)
                )

            asset_data = {
                "id": asset.id if asset else None,
                "serial_number": asset.serial_number if asset else None,
                "brand": asset.brand if asset else None,
                "model_or_pn": asset.model_or_pn if asset else None,
                "status": asset.status if asset else None,
                "category": {
                    "id": cat.id if cat else None,
                    "name_en": cat.name_en if cat else None,
                    "name_ar": cat.name_ar if cat else None,
                }
            }

            if cat and cat.name_en and cat.name_en.lower() in ['computer', 'pc', 'laptop']:
                specs_obj = getattr(asset, 'computerasset', None)
                
                if specs_obj:
                    asset_data["specs"] = {
                        "processor": getattr(specs_obj, 'processor', None),
                        "ram": getattr(specs_obj, 'memory_ram', None),
                        "storage": getattr(specs_obj, 'hard_disk', None),
                        "pc_type": getattr(specs_obj, 'pc_type', None),
                    }
                else:
                    asset_data["specs"] = "No specs recorded for this computer"

            data.append({
                "assignment_id": custody.id,
                "assignment_date": custody.assignment_date,
                "notes": custody.notes,
                "asset_id": asset.id if asset else None,
                "employee": {
                    "employee_code": emp.employee_code if emp else None,
                    "name_en": emp.name_en if emp else None,
                    "name_ar": emp.name_ar if emp else None,
                    "structure_id": struct.id if struct else None,
                    "assignment_type": "employee" if emp else "structure",
                    "branch_name": branch_name,
                    "sector_name": sector_name,
                    "department_name": department_name
                },
                "asset": asset_data
            })

        if page is not None and paginator is not None:
            return paginator.get_paginated_response(data)

        return Response(data, status=status.HTTP_200_OK)

    except Exception as e:
        return Response(
            {"error": str(e)},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def get_assignments_by_employee_code(request, emp_code):
    """
    API View to retrieve all active/past assignments for an employee with asset category.
    """
    # 🔒 Authorization Check
    if not request.user.has_perm('custody.view_consumercustody'):
        return Response(
            {"error": "You do not have permission to view employee assignments."}, 
            status=status.HTTP_403_FORBIDDEN
        )

    try:
        assignments = ConsumerCustody.objects.filter(
            employee__employee_code=emp_code
        )
        
        serializer = CustodyAssignmentLookupSerializer(assignments, many=True)
        custom_data = serializer.data
        
        # Loop through the serialized results and manually inject the category string
        for index, assignment in enumerate(assignments):
            # Safe traversal: asset -> category -> category name field (e.g., name)
            if assignment.asset and hasattr(assignment.asset, 'category'):
                # Adjust '.name' to whatever field holds your category's string name (e.g., .name_en)
                category_name = assignment.asset.category.name if hasattr(assignment.asset.category, 'name') else str(assignment.asset.category)
                custom_data[index]['asset_category'] = category_name
            else:
                custom_data[index]['asset_category'] = None

        return Response(custom_data, status=status.HTTP_200_OK)
        
    except Exception as e:
        return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)





import pandas as pd
from django.db import transaction
from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework import status
from django.db.models import IntegerField, Max
from django.db.models.functions import Cast
from apps.organization.models import Branch, Sector, Department, BranchStructure
from apps.custody.models import Employee, ConsumerCustody
from apps.hardware_specs.models import ComputerAsset, BaseAsset, AssetCategory


def get_next_asset_code():
    """
    Returns the next numeric asset code (max numeric asset_code + 1),
    ignoring non-numeric codes such as 'temp-6189'.
    """
    max_code = (
        BaseAsset.objects.filter(asset_code__regex=r"^\d+$")
        .annotate(code_num=Cast("asset_code", output_field=IntegerField()))
        .aggregate(max_num=Max("code_num"))
        .get("max_num")
    )

    if max_code is not None:
        return str(max_code + 1)
    return "1"
# def clean_val(row, idx):
#     """Safely retrieves and cleans column values from a DataFrame row, removing float .0 suffixes."""
#     if idx < len(row) and pd.notna(row[idx]):
#         val = row[idx]
        
#         if isinstance(val, float) and val.is_integer():
#             val = int(val)
            
#         val_str = str(val).strip()
        
#         if val_str.endswith('.0'):
#             val_str = val_str[:-2]
            
#         return val_str if val_str.lower() != 'nan' and val_str != '' else None
#     return None

# @api_view(['POST'])
# @permission_classes([IsAuthenticated])
# def import_computers_from_excel(request):
#     """
#     API view to process bulk importing and assignment of Computers from structured Excel sheet.
#     Handles positional extractions, organizational lookups safely, and skips blank trailing rows.
#     """
#     if not request.user.has_perm('custody.add_consumercustody'):
#         return Response(
#             {"error": "You do not have permission to import and assign computer custody."}, 
#             status=status.HTTP_403_FORBIDDEN
#         )

#     file = request.FILES.get('file')
    
#     # 1. Validate File Upload
#     if not file:
#         return Response({"error": "No file uploaded."}, status=status.HTTP_400_BAD_REQUEST)
    
#     if not (file.name.endswith('.xls') or file.name.endswith('.xlsx')):
#         return Response({"error": "Invalid file type. Please upload an Excel sheet (.xls, .xlsx)."}, status=status.HTTP_400_BAD_REQUEST)

#     # 2. Fetch or Create Required 'Computer' AssetCategory
#     computer_category = AssetCategory.objects.filter(name_en__iexact="Computer").first()
#     if not computer_category:
#         computer_category = AssetCategory.objects.filter(id=8).first()
#     if not computer_category:
#         computer_category, _ = AssetCategory.objects.get_or_create(
#             name_en="Computer",
#             defaults={"name_ar": "حواسب وآلات حاسبة", "category_type": "base_asset", "code": "PC"}
#         )

#     try:
#         # Read file with dtype=str to preserve exact codes and leading zeros
#         df = pd.read_excel(file, sheet_name=0, header=None, skiprows=4, dtype=str)
        
#         success_logs = []
#         error_logs = []
#         processed_serials_in_file = set()

#         for index, row in df.iterrows():
#             row_number = index + 5  # Offsets skipped headers and zero-based index

#             # ------------------------------------------------------------------
#             # STEP A: Extract raw row strings BEFORE touching database or transactions
#             # ------------------------------------------------------------------
#             branch_name = clean_val(row, 0)
#             sector_name = clean_val(row, 1)
#             dept_name   = clean_val(row, 2)
#             emp_code    = clean_val(row, 3)
#             emp_name    = clean_val(row, 4)

#             laptop_flag  = clean_val(row, 7)
#             desktop_flag = clean_val(row, 9)
#             pc_type = "Laptop" if laptop_flag else "Desktop"

#             brand       = clean_val(row, 11)
#             model       = clean_val(row, 12)
#             serial_num  = clean_val(row, 13)
#             processor   = clean_val(row, 14)
#             memory      = clean_val(row, 15)
#             hard_disk   = clean_val(row, 16)

#             mon_brand   = clean_val(row, 18)
#             mon_model   = clean_val(row, 19)
#             mon_inches  = clean_val(row, 20)
#             mon_serial  = clean_val(row, 21)

#             kb_brand    = clean_val(row, 24)
#             kb_model    = clean_val(row, 25)
#             kb_serial   = clean_val(row, 26)

#             ms_brand    = clean_val(row, 28)
#             ms_model    = clean_val(row, 29)
#             ms_serial   = clean_val(row, 30)

#             bag_brand   = clean_val(row, 32)
#             bag_desc    = clean_val(row, 33)

#             # ------------------------------------------------------------------
#             # STEP B: Skip empty trailing rows (like Row 84) BEFORE database calls
#             # ------------------------------------------------------------------
#             if not serial_num and not any([branch_name, sector_name, dept_name, emp_code, brand, model]):
#                 continue

#             if not serial_num:
#                 error_logs.append(f"Row {row_number}: Skipped - Serial Number is missing.")
#                 continue
                
#             if not emp_code:
#                 error_logs.append(f"Row {row_number}: Skipped - Employee Code is missing.")
#                 continue

#             if serial_num in processed_serials_in_file:
#                 error_logs.append(f"Row {row_number}: Skipped - Duplicate Serial Number '{serial_num}' found multiple times in this file.")
#                 continue
            
#             processed_serials_in_file.add(serial_num)

#             # ------------------------------------------------------------------
#             # STEP C: Database Execution inside isolated atomic block
#             # ------------------------------------------------------------------
#             try:
#                 with transaction.atomic():
#                     # 1. Database Duplicate Check
#                     existing_base_asset = BaseAsset.objects.filter(serial_number=serial_num).first()
#                     computer = None

#                     if existing_base_asset:
#                         if existing_base_asset.status == 'assigned':
#                             error_logs.append(f"Row {row_number}: Skipped - Asset '{serial_num}' is already assigned to an employee.")
#                             continue
#                         elif existing_base_asset.status in ['maintenance', 'scrapped']:
#                             status_display = existing_base_asset.get_status_display()
#                             error_logs.append(f"Row {row_number}: Skipped - Asset '{serial_num}' cannot be assigned (Status: {status_display}).")
#                             continue
                        
#                         try:
#                             computer = existing_base_asset.computerasset
#                         except ComputerAsset.DoesNotExist:
#                             error_logs.append(f"Row {row_number}: Skipped - Serial '{serial_num}' exists under a non-computer category.")
#                             continue

#                     # 2. Safe Organization Lookups
#                     branch = None
#                     if branch_name:
#                         branch = Branch.objects.filter(
#                             Q(name_en__iexact=branch_name) | Q(name_ar__iexact=branch_name)
#                         ).first()
                    
#                     if not branch:
#                         error_logs.append(f"Row {row_number}: Skipped - Branch '{branch_name}' does not exist.")
#                         continue
                        
#                     sector = None
#                     if sector_name:
#                         sector = Sector.objects.filter(sector_name__iexact=sector_name).first()
                    
#                     if not sector:
#                         error_logs.append(f"Row {row_number}: Skipped - Sector '{sector_name}' does not exist.")
#                         continue
                        
#                     department = None
#                     if dept_name:
#                         department = Department.objects.filter(name__iexact=dept_name).first()
                    
#                     if not department:
#                         error_logs.append(f"Row {row_number}: Skipped - Department '{dept_name}' does not exist.")
#                         continue

#                     branch_struct, _ = BranchStructure.objects.get_or_create(
#                         branch=branch,
#                         sector=sector,
#                         department=department
#                     )

#                     # 3. Safe Employee Lookup
#                     employee, _ = Employee.objects.get_or_create(
#                         employee_code=emp_code.strip(),
#                         defaults={
#                             'name_ar': emp_name or emp_code.strip(),
#                             'branch_structure': branch_struct
#                         }
#                     )

#                     # 4. Create or Update Computer Asset
#                     if computer:
#                         computer.brand = brand or computer.brand
#                         computer.model_or_pn = model or computer.model_or_pn
#                         computer.pc_type = pc_type or computer.pc_type
#                         computer.processor = processor or computer.processor
#                         computer.memory_ram = memory or computer.memory_ram
#                         computer.hard_disk = hard_disk or computer.hard_disk

#                         computer.monitor_brand = mon_brand
#                         computer.monitor_model = mon_model
#                         computer.monitor_inches = mon_inches
#                         computer.monitor_serial = mon_serial

#                         computer.keyboard_brand = kb_brand
#                         computer.keyboard_model = kb_model
#                         computer.keyboard_serial = kb_serial

#                         computer.mouse_brand = ms_brand
#                         computer.mouse_model = ms_model
#                         computer.mouse_serial = ms_serial

#                         computer.bag_brand = bag_brand
#                         computer.bag_model_or_description = bag_desc

#                         if not computer.created_at:
#                             computer.created_at = timezone.now()

#                         computer.save()
#                     else:
#                         new_asset_code = get_next_asset_code()
#                         computer = ComputerAsset.objects.create(
#                             asset_code=new_asset_code,
#                             category=computer_category,
#                             pc_type=pc_type,
#                             serial_number=serial_num,
#                             brand=brand or "Generic",
#                             model_or_pn=model or "",
#                             processor=processor,
#                             memory_ram=memory,
#                             hard_disk=hard_disk,
#                             status='in_stock',
#                             created_at=timezone.now(),
#                             monitor_brand=mon_brand,
#                             monitor_model=mon_model,
#                             monitor_inches=mon_inches,
#                             monitor_serial=mon_serial,
#                             keyboard_brand=kb_brand,
#                             keyboard_model=kb_model,
#                             keyboard_serial=kb_serial,
#                             mouse_brand=ms_brand,
#                             mouse_model=ms_model,
#                             mouse_serial=ms_serial,
#                             bag_brand=bag_brand,
#                             bag_model_or_description=bag_desc
#                         )

#                     # 5. Assign Custody
#                     ConsumerCustody.objects.create(
#                         asset=computer,
#                         employee=employee,
#                         branch_structure=None,
#                         action_type='issue',
#                         assignment_date=timezone.now().date(),
#                         assigned_by=request.user if request.user.is_authenticated else None,
#                         notes="Bulk imported and assigned via Excel"
#                     )

#                     computer.status = 'assigned'
#                     if not computer.created_at:
#                         computer.created_at = timezone.now()
#                     computer.save()

#                     success_logs.append(f"Row {row_number}: Successfully assigned Computer '{serial_num}' and accessories to Employee '{emp_code}'.")

#             except Exception as row_error:
#                 error_logs.append(f"Row {row_number}: Skipped due to error - {str(row_error)}")
#                 continue

#         return Response({
#             "message": "File processing completed.",
#             "success_count": len(success_logs),
#             "error_count": len(error_logs),
#             "success_logs": success_logs,
#             "error_logs": error_logs
#         }, status=status.HTTP_200_OK)

#     except Exception as e:
#         return Response({"error": f"Failed to process file: {str(e)}"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

# @api_view(['POST'])
# @permission_classes([IsAuthenticated])
# def import_computers_from_excel(request):
#     """
#     API view to process bulk importing and assignment of Computers from structured Excel sheet.
#     Handles positional extractions, organizational lookups safely, and skips blank trailing rows.
#     """
#     if not request.user.has_perm('custody.add_consumercustody'):
#         return Response(
#             {"error": "You do not have permission to import and assign computer custody."}, 
#             status=status.HTTP_403_FORBIDDEN
#         )

#     file = request.FILES.get('file')
    
#     # 1. Validate File Upload
#     if not file:
#         return Response({"error": "No file uploaded."}, status=status.HTTP_400_BAD_REQUEST)
    
#     if not (file.name.endswith('.xls') or file.name.endswith('.xlsx')):
#         return Response({"error": "Invalid file type. Please upload an Excel sheet (.xls, .xlsx)."}, status=status.HTTP_400_BAD_REQUEST)

#     # 2. Fetch or Create Required 'Computer' AssetCategory
#     computer_category = AssetCategory.objects.filter(name_en__iexact="Computer").first()
#     if not computer_category:
#         computer_category = AssetCategory.objects.filter(id=8).first()
#     if not computer_category:
#         computer_category, _ = AssetCategory.objects.get_or_create(
#             name_en="Computer",
#             defaults={"name_ar": "حواسب وآلات حاسبة", "category_type": "base_asset", "code": "PC"}
#         )

#     try:
#         # Read file with dtype=str to preserve exact codes and leading zeros
#         df = pd.read_excel(file, sheet_name=0, header=None, skiprows=4, dtype=str)
        
#         success_logs = []
#         error_logs = []
#         processed_serials_in_file = set()

#         for index, row in df.iterrows():
#             row_number = index + 5  # Offsets skipped headers and zero-based index

#             # ------------------------------------------------------------------
#             # STEP A: Extract raw row strings BEFORE touching database or transactions
#             # ------------------------------------------------------------------
#             branch_name = clean_val(row, 0)
#             sector_name = clean_val(row, 1)
#             dept_name   = clean_val(row, 2)
#             emp_code    = clean_val(row, 3)
#             emp_name    = clean_val(row, 4)

#             laptop_flag  = clean_val(row, 7)
#             desktop_flag = clean_val(row, 9)
#             pc_type = "Laptop" if laptop_flag else "Desktop"

#             brand       = clean_val(row, 11)
#             model       = clean_val(row, 12)
#             serial_num  = clean_val(row, 13)
#             processor   = clean_val(row, 14)
#             memory      = clean_val(row, 15)
#             hard_disk   = clean_val(row, 16)

#             mon_brand   = clean_val(row, 18)
#             mon_model   = clean_val(row, 19)
#             mon_inches  = clean_val(row, 20)
#             mon_serial  = clean_val(row, 21)

#             kb_brand    = clean_val(row, 24)
#             kb_model    = clean_val(row, 25)
#             kb_serial   = clean_val(row, 26)

#             ms_brand    = clean_val(row, 28)
#             ms_model    = clean_val(row, 29)
#             ms_serial   = clean_val(row, 30)

#             bag_brand   = clean_val(row, 32)
#             bag_desc    = clean_val(row, 33)

#             # ------------------------------------------------------------------
#             # STEP B: Skip empty trailing rows (like Row 84) BEFORE database calls
#             # ------------------------------------------------------------------
#             if not serial_num and not any([branch_name, sector_name, dept_name, emp_code, brand, model]):
#                 continue

#             if not serial_num:
#                 error_logs.append(f"Row {row_number}: Skipped - Serial Number is missing.")
#                 continue
                
#             if not emp_code:
#                 error_logs.append(f"Row {row_number}: Skipped - Employee Code is missing.")
#                 continue

#             if serial_num in processed_serials_in_file:
#                 error_logs.append(f"Row {row_number}: Skipped - Duplicate Serial Number '{serial_num}' found multiple times in this file.")
#                 continue
            
#             processed_serials_in_file.add(serial_num)

#             # ------------------------------------------------------------------
#             # STEP C: Database Execution inside isolated atomic block
#             # ------------------------------------------------------------------
#             try:
#                 with transaction.atomic():
#                     # 1. Database Duplicate Check
#                     existing_base_asset = BaseAsset.objects.filter(serial_number=serial_num).first()
#                     computer = None

#                     if existing_base_asset:
#                         if existing_base_asset.status == 'assigned':
#                             error_logs.append(f"Row {row_number}: Skipped - Asset '{serial_num}' is already assigned to an employee.")
#                             continue
#                         elif existing_base_asset.status in ['maintenance', 'scrapped']:
#                             status_display = existing_base_asset.get_status_display()
#                             error_logs.append(f"Row {row_number}: Skipped - Asset '{serial_num}' cannot be assigned (Status: {status_display}).")
#                             continue
                        
#                         try:
#                             computer = existing_base_asset.computerasset
#                         except ComputerAsset.DoesNotExist:
#                             error_logs.append(f"Row {row_number}: Skipped - Serial '{serial_num}' exists under a non-computer category.")
#                             continue

#                     # 2. Safe Organization Lookups
#                     branch = None
#                     if branch_name:
#                         branch = Branch.objects.filter(
#                             Q(name_en__iexact=branch_name) | Q(name_ar__iexact=branch_name)
#                         ).first()
                    
#                     if not branch:
#                         error_logs.append(f"Row {row_number}: Skipped - Branch '{branch_name}' does not exist.")
#                         continue
                        
#                     sector = None
#                     if sector_name:
#                         sector = Sector.objects.filter(sector_name__iexact=sector_name).first()
                    
#                     if not sector:
#                         error_logs.append(f"Row {row_number}: Skipped - Sector '{sector_name}' does not exist.")
#                         continue
                        
#                     department = None
#                     if dept_name:
#                         department = Department.objects.filter(name__iexact=dept_name).first()
                    
#                     if not department:
#                         error_logs.append(f"Row {row_number}: Skipped - Department '{dept_name}' does not exist.")
#                         continue

#                     branch_struct, _ = BranchStructure.objects.get_or_create(
#                         branch=branch,
#                         sector=sector,
#                         department=department
#                     )

#                     # 3. Safe Employee Lookup
#                     employee, _ = Employee.objects.get_or_create(
#                         employee_code=emp_code.strip(),
#                         defaults={
#                             'name_ar': emp_name or emp_code.strip(),
#                             'branch_structure': branch_struct
#                         }
#                     )

#                     # 4. Create or Update Computer Asset
#                     if computer:
#                         computer.brand = brand or computer.brand
#                         computer.model_or_pn = model or computer.model_or_pn
#                         computer.pc_type = pc_type or computer.pc_type
#                         computer.processor = processor or computer.processor
#                         computer.memory_ram = memory or computer.memory_ram
#                         computer.hard_disk = hard_disk or computer.hard_disk

#                         computer.monitor_brand = mon_brand
#                         computer.monitor_model = mon_model
#                         computer.monitor_inches = mon_inches
#                         computer.monitor_serial = mon_serial

#                         computer.keyboard_brand = kb_brand
#                         computer.keyboard_model = kb_model
#                         computer.keyboard_serial = kb_serial

#                         computer.mouse_brand = ms_brand
#                         computer.mouse_model = ms_model
#                         computer.mouse_serial = ms_serial

#                         computer.bag_brand = bag_brand
#                         computer.bag_model_or_description = bag_desc

#                         if not computer.created_at:
#                             computer.created_at = timezone.now()

#                         computer.save()
#                     else:
#                         new_asset_code = get_next_asset_code()
#                         computer = ComputerAsset.objects.create(
#                             asset_code=new_asset_code,
#                             category=computer_category,
#                             pc_type=pc_type,
#                             serial_number=serial_num,
#                             brand=brand or "Generic",
#                             model_or_pn=model or "",
#                             processor=processor,
#                             memory_ram=memory,
#                             hard_disk=hard_disk,
#                             status='in_stock',
#                             created_at=timezone.now(),
#                             monitor_brand=mon_brand,
#                             monitor_model=mon_model,
#                             monitor_inches=mon_inches,
#                             monitor_serial=mon_serial,
#                             keyboard_brand=kb_brand,
#                             keyboard_model=kb_model,
#                             keyboard_serial=kb_serial,
#                             mouse_brand=ms_brand,
#                             mouse_model=ms_model,
#                             mouse_serial=ms_serial,
#                             bag_brand=bag_brand,
#                             bag_model_or_description=bag_desc
#                         )

#                     # 5. Assign Custody
#                     ConsumerCustody.objects.create(
#                         asset=computer,
#                         employee=employee,
#                         branch_structure=None,
#                         action_type='issue',
#                         assignment_date=timezone.now().date(),
#                         assigned_by=request.user if request.user.is_authenticated else None,
#                         notes="Bulk imported and assigned via Excel"
#                     )

#                     computer.status = 'assigned'
#                     if not computer.created_at:
#                         computer.created_at = timezone.now()
#                     computer.save()

#                     success_logs.append(f"Row {row_number}: Successfully assigned Computer '{serial_num}' and accessories to Employee '{emp_code}'.")

#             except Exception as row_error:
#                 error_logs.append(f"Row {row_number}: Skipped due to error - {str(row_error)}")
#                 continue

#         return Response({
#             "message": "File processing completed.",
#             "success_count": len(success_logs),
#             "error_count": len(error_logs),
#             "success_logs": success_logs,
#             "error_logs": error_logs
#         }, status=status.HTTP_200_OK)

#     except Exception as e:
#         return Response({"error": f"Failed to process file: {str(e)}"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)




import re

# def normalize_ar_text(text, strip_al_prefix=False):
#     """
#     تطهير معالجة النصوص العربية بمرونة عالية:
#     - توحيد الهمزات (أ، إ، آ -> ا)
#     - توحيد الياء والياء اللينة (ى -> ي)
#     - توحيد التاء المربوطة والهاء (ة -> ه)
#     - إزالة التشكيل والمُسافات الزائدة
#     - (اختياري) إزالة "الـ" التعريف من بداية أي كلمة في الجملة
#     """
#     if not text:
#         return ""
#     text = str(text).strip()

#     # 1. إزالة التشكيل
#     text = re.sub(r'[\u064B-\u0652]', '', text)

#     # 2. توحيد الهمزات والألف
#     text = re.sub(r'[إأآا]', 'ا', text)

#     # 3. توحيد الياء والياء اللينة
#     text = re.sub(r'[ىي]', 'ي', text)

#     # 4. توحيد التاء المربوطة والهاء
#     text = re.sub(r'[ةه]', 'ه', text)

#     # 5. معالجة "الـ" التعريف على مستوى كل كلمة داخل العبارة
#     if strip_al_prefix:
#         words = text.split()
#         cleaned_words = []
#         for word in words:
#             if word.startswith("ال") and len(word) > 3:
#                 word = word[2:]
#             cleaned_words.append(word)
#         text = " ".join(cleaned_words)

#     return text.lower().strip()


# def find_matching_object(model_class, field_name, search_value):
#     """
#     دالة بحث ذكية تطابق الأسماء المركبة حتى لو وُجدت "الـ" التعريف في أجزاء الكلمات
#     مثل: (سلاسل امداد ↔ سلاسل الإمداد) أو (ادارة مشتريات ↔ إدارة المشتريات).
#     """
#     if not search_value:
#         return None

#     raw_search = search_value.strip()

#     # 1. مطابقة مباشرة بالـ ORM (Exact / iexact)
#     obj = model_class.objects.filter(**{f"{field_name}__iexact": raw_search}).first()
#     if obj:
#         return obj

#     # 2. مطابقة بالتطابق النصي الأساسي (بدون "الـ" Stripping)
#     norm_search_basic = normalize_ar_text(raw_search, strip_al_prefix=False)
#     all_records = list(model_class.objects.all())

#     for rec in all_records:
#         rec_val = getattr(rec, field_name, "")
#         if rec_val and normalize_ar_text(rec_val, strip_al_prefix=False) == norm_search_basic:
#             return rec

#     # 3. مطابقة متقدمة بتجريد "الـ" التعريف من كل كلمات الجملة (Word-by-Word Al-Stripping)
#     norm_search_no_al = normalize_ar_text(raw_search, strip_al_prefix=True)
#     for rec in all_records:
#         rec_val = getattr(rec, field_name, "")
#         if rec_val and normalize_ar_text(rec_val, strip_al_prefix=True) == norm_search_no_al:
#             return rec

#     return None


def normalize_ar_text(text, strip_al_prefix=False):
    """
    تطبيع النصوص العربية: توحيد الألف والياء والتاء المربوطة، إزالة التشكيل،
    ومع خيار إزالة 'الـ' التعريف من بداية كل كلمة في الجملة.
    """
    if not text:
        return ""
    s = str(text).strip().lower()
    # إزالة التشكيل وعلامات التطويل
    s = re.sub(r'[\u064B-\u065F\u0670\u0640]', '', s)
    # توحيد الهمزات والألف
    s = re.sub(r'[أإآ]', 'ا', s)
    # توحيد التاء المربوطة والهاء، والألف المقصورة والياء
    s = s.replace('ة', 'ه').replace('ى', 'ي')
    # توحيد المسافات
    s = re.sub(r'\s+', ' ', s).strip()

    if strip_al_prefix:
        words = s.split(' ')
        cleaned_words = [
            w[2:] if (w.startswith('ال') and len(w) > 3) else w
            for w in words
        ]
        s = ' '.join(cleaned_words)

    return s


def find_matching_object(model_class, field_name, search_value):
    """
    دالة بحث ذكية تطابق الأسماء المركبة حتى لو وُجدت "الـ" التعريف في أجزاء الكلمات
    مثل: (سلاسل امداد ↔ سلاسل الإمداد) أو (ادارة مشتريات ↔ إدارة المشتريات).
    """
    if not search_value:
        return None

    raw_search = str(search_value).strip()

    # 1. مطابقة مباشرة بالـ ORM (Exact / iexact)
    obj = model_class.objects.filter(**{f"{field_name}__iexact": raw_search}).first()
    if obj:
        return obj

    # 2. مطابقة بالتطابق النصي الأساسي (بدون "الـ" Stripping)
    norm_search_basic = normalize_ar_text(raw_search, strip_al_prefix=False)
    all_records = list(model_class.objects.all())

    for rec in all_records:
        rec_val = getattr(rec, field_name, "")
        if rec_val and normalize_ar_text(rec_val, strip_al_prefix=False) == norm_search_basic:
            return rec

    # 3. مطابقة متقدمة بتجريد "الـ" التعريف من كل كلمات الجملة (Word-by-Word Al-Stripping)
    norm_search_no_al = normalize_ar_text(raw_search, strip_al_prefix=True)
    for rec in all_records:
        rec_val = getattr(rec, field_name, "")
        if rec_val and normalize_ar_text(rec_val, strip_al_prefix=True) == norm_search_no_al:
            return rec

    return None

# ==============================================================================
# Full View API Implementation
# ==============================================================================

@api_view(['POST'])
@permission_classes([IsAuthenticated])
def import_printers_from_excel(request):
    """
    API view to process bulk importing and assignment of Printers from structured Excel sheet.
    Supports per-row isolation, strict custody assignment (Employee OR Branch Layout),
    and normalized text lookups for Branch, Sector, and Department without ORM field errors.
    """
    if not request.user.has_perm('custody.add_consumercustody'):
        return Response(
            {"error": "You do not have permission to import and assign printer custody."}, 
            status=status.HTTP_403_FORBIDDEN
        )

    file = request.FILES.get('file')
    if not file:
        return Response({"error": "No file uploaded."}, status=status.HTTP_400_BAD_REQUEST)
    
    if not (file.name.endswith('.xls') or file.name.endswith('.xlsx')):
        return Response({"error": "Invalid file type. Please upload an Excel sheet (.xls, .xlsx)."}, status=status.HTTP_400_BAD_REQUEST)

    # 1. Fetch or Create Required 'Printer' Category
    printer_category = AssetCategory.objects.filter(name_en__iexact="Printer").first()
    if not printer_category:
        printer_category, _ = AssetCategory.objects.get_or_create(
            name_en="Printer",
            defaults={"name_ar": "طابعات", "category_type": "base_asset", "code": "PTR"}
        )

    try:
        df = pd.read_excel(file, sheet_name=0, header=None, skiprows=4, dtype=str)
        
        success_logs = []
        error_logs = []
        processed_serials_in_file = set()

        for index, row in df.iterrows():
            row_number = index + 5  # Offsets header rows to match Excel sheet row number

            # Extract raw row strings
            branch_name = clean_val(row, 0)
            sector_name = clean_val(row, 1)
            dept_name   = clean_val(row, 2)
            emp_code    = clean_val(row, 3)
            emp_name    = clean_val(row, 4)

            brand       = clean_val(row, 9)
            model       = clean_val(row, 10)
            serial_num  = clean_val(row, 13) or clean_val(row, 12)

            # Skip trailing blank background rows
            if not serial_num and not any([branch_name, sector_name, dept_name, emp_code, brand, model]):
                continue

            if not serial_num:
                error_logs.append(f"Row {row_number}: Skipped - Serial Number is missing.")
                continue

            if serial_num in processed_serials_in_file:
                error_logs.append(f"Row {row_number}: Skipped - Duplicate Serial Number '{serial_num}' found in file.")
                continue
            processed_serials_in_file.add(serial_num)

            # Isolated Per-Row Atomic Transaction
            try:
                with transaction.atomic():
                    # A. Database Asset Duplicate Check
                    existing_base_asset = BaseAsset.objects.filter(serial_number=serial_num).first()
                    printer = None

                    if existing_base_asset:
                        if existing_base_asset.status == 'assigned':
                            error_logs.append(f"Row {row_number}: Skipped - Printer '{serial_num}' is already assigned.")
                            continue
                        elif existing_base_asset.status in ['maintenance', 'scrapped']:
                            status_display = existing_base_asset.get_status_display()
                            error_logs.append(f"Row {row_number}: Skipped - Printer '{serial_num}' cannot be assigned (Status: {status_display}).")
                            continue
                        
                        try:
                            printer = existing_base_asset.printerasset
                        except PrinterAsset.DoesNotExist:
                            error_logs.append(f"Row {row_number}: Skipped - Serial '{serial_num}' exists under a non-printer category.")
                            continue

                    # B. Normalized Organizational Structure Resolution
                    branch_struct = None
                    if branch_name:
                        # 1. Search Branch safely across English (name_en) and Arabic (name_ar) fields
                        branch = find_matching_object(Branch, 'name_ar', branch_name) or \
                                 find_matching_object(Branch, 'name_en', branch_name)

                        if not branch:
                            error_logs.append(f"Row {row_number}: Skipped - Branch '{branch_name}' does not exist in database.")
                            continue

                        # 2. Search Sector safely via sector_name
                        sector = None
                        if sector_name:
                            sector = find_matching_object(Sector, 'sector_name', sector_name)
                            if not sector:
                                error_logs.append(f"Row {row_number}: Skipped - Sector '{sector_name}' does not exist in database.")
                                continue

                        # 3. Search Department safely via name
                        department = None
                        if dept_name:
                            department = find_matching_object(Department, 'name', dept_name)
                            if not department:
                                error_logs.append(f"Row {row_number}: Skipped - Department '{dept_name}' does not exist in database.")
                                continue

                        # Lookup or Create unified BranchStructure
                        branch_struct = BranchStructure.objects.filter(
                            branch=branch,
                            sector=sector,
                            department=department
                        ).first()

                        if not branch_struct:
                            branch_struct = BranchStructure.objects.create(
                                branch=branch,
                                sector=sector,
                                department=department
                            )

                    # C. Employee Resolution & Location Sync
                    employee = None
                    if emp_code and emp_code.strip() != '*':
                        employee, created = Employee.objects.get_or_create(
                            employee_code=emp_code.strip(),
                            defaults={
                                'name_ar': emp_name or emp_code.strip(),
                                'branch_structure': branch_struct
                            }
                        )
                        if branch_struct and employee.branch_structure != branch_struct:
                            employee.branch_structure = branch_struct
                            if emp_name and not employee.name_ar:
                                employee.name_ar = emp_name
                            employee.save()

                    # D. Create or Update Printer Asset
                    if printer:
                        printer.brand = brand or printer.brand
                        printer.model_or_pn = model or printer.model_or_pn
                        printer.save()
                    else:
                        new_asset_code = get_next_asset_code()
                        printer = PrinterAsset.objects.create(
                            asset_code=new_asset_code,
                            category=printer_category,
                            serial_number=serial_num,
                            brand=brand or "Generic",
                            model_or_pn=model or "",
                            status='in_stock',
                            created_at=timezone.now()
                        )

                    # E. Assign Custody (Employee OR Branch Structure layout)
                    ConsumerCustody.objects.create(
                        asset=printer,
                        employee=employee,
                        branch_structure=branch_struct if not employee else None,  # Assigns directly to location layout if no employee
                        action_type='issue',
                        assignment_date=timezone.now().date(),
                        assigned_by=request.user if request.user.is_authenticated else None,
                        notes="Bulk imported and assigned via Excel"
                    )

                    printer.status = 'assigned'
                    printer.save()

                    target_str = f"Employee '{emp_code}'" if employee else f"Branch Layout '{branch_name}'"
                    success_logs.append(f"Row {row_number}: Successfully assigned Printer '{serial_num}' to {target_str}.")

            except Exception as row_error:
                error_logs.append(f"Row {row_number}: Skipped due to error - {str(row_error)}")
                continue

        return Response({
            "message": "File processing completed.",
            "success_count": len(success_logs),
            "error_count": len(error_logs),
            "success_logs": success_logs,
            "error_logs": error_logs
        }, status=status.HTTP_200_OK)

    except Exception as e:
        return Response({"error": f"Failed to process file: {str(e)}"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)



@api_view(['POST'])
@permission_classes([IsAuthenticated])
def complete_repair(request):
    """
    API view to complete asset repair:
    - Sets BaseAsset.status directly to 'assigned'.
    - Closes active 'maintenance' custody trace by filling return_date.
    - Creates a NEW ConsumerCustody log with action_type='issue'.
    - Ensures mutual exclusivity between employee and branch_structure.
    """
    serial = request.data.get('serial_number') or request.data.get('old_serial_number') or request.data.get('asset_code')
    emp_code = request.data.get('employee_code')
    structure_id = request.data.get('branch_structure_id') or request.data.get('structure_id')
    user_notes = request.data.get('notes', 'repaired and ready to work')
    it_technician = request.user if request.user.is_authenticated else None

    if not serial:
        return Response({"error": "serial_number is required."}, status=status.HTTP_400_BAD_REQUEST)

    try:
        with transaction.atomic():
            # 1. Fetch asset by serial_number or asset_code
            asset = BaseAsset.objects.filter(serial_number=serial).first() or BaseAsset.objects.filter(asset_code=serial).first()
            if not asset:
                return Response({"error": f"Asset '{serial}' not found."}, status=status.HTTP_404_NOT_FOUND)

            current_date = timezone.now().date()

            # 2. Close active maintenance trace if present
            active_maintenance = asset.custody_history.filter(
                action_type='maintenance',
                return_date__isnull=True
            ).first()

            if active_maintenance:
                active_maintenance.return_date = current_date
                active_maintenance.notes = f"Closed repair on {current_date}: {user_notes}"
                active_maintenance.save()

            # 3. Resolve Employee and Branch Structure target
            employee_obj = None
            if emp_code:
                employee_obj = Employee.objects.filter(employee_code=emp_code).first()
            elif active_maintenance and active_maintenance.employee:
                employee_obj = active_maintenance.employee

            structure_obj = None
            # 🌟 Exclusive assignment rule: Assign to Employee OR Branch Structure, never both!
            if not employee_obj:
                if structure_id:
                    structure_obj = BranchStructure.objects.filter(pk=structure_id).first()
                elif active_maintenance and active_maintenance.branch_structure:
                    structure_obj = active_maintenance.branch_structure

            # 4. Validation Check
            if not employee_obj and not structure_obj:
                return Response(
                    {"error": "You must assign this asset to an Employee or a Branch Structure."}, 
                    status=status.HTTP_400_BAD_REQUEST
                )

            # 5. Create new ConsumerCustody entry with action_type='issue'
            ConsumerCustody.objects.create(
                asset=asset,
                employee=employee_obj,
                branch_structure=structure_obj,
                action_type='issue',
                assignment_date=current_date,
                assigned_by=it_technician,
                reason="Repair Completed",
                notes=user_notes
            )

            # 6. Update BaseAsset status to 'assigned'
            asset.status = 'assigned'
            asset.save()

        return Response({
            "message": f"Asset {serial} status updated to assigned successfully.",
            "status": asset.status
        }, status=status.HTTP_200_OK)

    except Exception as e:
        return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
    


from django.db import transaction
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework import status
from .models import BaseAsset


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def update_asset_maintenance_status(request, asset_code):
    """
    Transitions asset status:
    - 'maintenance' -> BaseAsset status: 'maintenance', Custody action: 'maintenance'
    - 'Repaired and ready to recieve' -> BaseAsset status: 'Repaired and ready to recieve', Custody action: 'Repaired and ready to recieve'
    - 'confirm_receipt' (or 'ready_to_assign') -> BaseAsset status: 'assigned', Custody action: 'received' (تم الاستلام)
    """
    target_action = request.data.get('action') # 'maintenance', 'Repaired and ready to recieve', or 'ready_to_assign' / 'confirm_receipt'
    notes = request.data.get('notes', '')

    if target_action not in ['maintenance', 'Repaired and ready to recieve', 'ready_to_assign', 'confirm_receipt']:
        return Response({'error': 'Invalid action parameter.'}, status=status.HTTP_400_BAD_REQUEST)

    try:
        with transaction.atomic():
            asset = BaseAsset.objects.get(asset_code=asset_code)
            
            # Fetch last custody to maintain employee / structure relationship
            last_custody = ConsumerCustody.objects.filter(asset=asset).order_by('-created_at').first()

            if target_action == 'maintenance':
                asset.status = 'maintenance'
                action_choice = 'maintenance'
            elif target_action == 'Repaired and ready to recieve':
                asset.status = 'Repaired and ready to recieve'
                action_choice = 'Repaired and ready to recieve'
            elif target_action in ['ready_to_assign', 'confirm_receipt']:
                asset.status = 'assigned'  # 👈 Set directly back to assigned
                action_choice = 'received' # 👈 Will render as 'تم الاستلام' in Arabic

            asset.save()

            # Create audit history log entry
            ConsumerCustody.objects.create(
                asset=asset,
                employee=last_custody.employee if last_custody else None,
                branch_structure=last_custody.branch_structure if last_custody else None,
                action_type=action_choice,
                assignment_date=timezone.now(),
                notes=notes,
                assigned_by=request.user
            )

        return Response(
            {"message": f"Asset status successfully updated to '{asset.status}'."}, 
            status=status.HTTP_200_OK
        )

    except BaseAsset.DoesNotExist:
        return Response({'error': 'Asset not found.'}, status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        return Response({'error': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
    """
    Transitions asset status between maintenance, repaired & ready, or in_stock/assigned,
    and logs a new ConsumerCustody entry with required assignment_date.
    """
    target_action = request.data.get('action') # 'maintenance', 'Repaired and ready to recieve', or 'ready_to_assign'
    notes = request.data.get('notes', '')

    if target_action not in ['maintenance', 'Repaired and ready to recieve', 'ready_to_assign']:
        return Response({'error': 'Invalid action parameter.'}, status=status.HTTP_400_BAD_REQUEST)

    try:
        with transaction.atomic():
            asset = BaseAsset.objects.get(asset_code=asset_code)
            
            # 1. Fetch latest custody record to retain employee/structure mapping if exists
            last_custody = ConsumerCustody.objects.filter(asset=asset).order_by('-created_at').first()

            if target_action == 'maintenance':
                asset.status = 'maintenance'
                action_choice = 'maintenance'
            elif target_action == 'Repaired and ready to recieve':
                asset.status = 'Repaired and ready to recieve'
                action_choice = 'Repaired and ready to recieve'
            elif target_action == 'ready_to_assign':
                asset.status = 'in_stock'
                action_choice = 'return'

            asset.save()

            # 2. Log entry in ConsumerCustody with assignment_date explicitly set
            ConsumerCustody.objects.create(
                asset=asset,
                employee=last_custody.employee if last_custody else None,
                branch_structure=last_custody.branch_structure if last_custody else None,
                action_type=action_choice,
                assignment_date=timezone.now(),  # 👈 Fixed: Explicitly populate required field
                notes=notes,
                assigned_by=request.user
            )

        return Response(
            {"message": f"Asset status successfully updated to '{asset.status}'."}, 
            status=status.HTTP_200_OK
        )

    except BaseAsset.DoesNotExist:
        return Response({'error': 'Asset not found.'}, status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        return Response({'error': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)





from datetime import datetime
import pandas as pd
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

# Import your models accordingly
# from your_app.models import (
#     AssetCategory, BaseAsset, ComputerAsset, ConsumerCustody,
#     Branch, Sector, Department, BranchStructure, Employee
# )

def clean_val(row, col_idx):
    """Safely extracts, cleans, and converts cell values to string or None."""
    if col_idx >= len(row):
        return None
    val = row[col_idx]
    if pd.isna(val) or val is None:
        return None
    val_str = str(val).strip()
    return val_str if val_str and val_str.lower() != 'nan' else None

def parse_date(date_val):
    """Parses Excel timestamp or string date to Python date object."""
    if not date_val:
        return None
    try:
        dt = pd.to_datetime(date_val)
        if pd.isna(dt):
            return None
        return dt.date()
    except Exception:
        return None


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def import_computers_from_excel(request):
    """
    API view to process bulk importing and assignment of Computers from structured Excel sheet.
    Requires emp_code for every row; skips row and logs error if missing.
    Continues when receipt_date is empty and stores assignment_date as None (displayed as '-' on frontend).
    """
    if not request.user.has_perm('custody.add_consumercustody'):
        return Response(
            {"error": "You do not have permission to import and assign computer custody."},
            status=status.HTTP_403_FORBIDDEN
        )

    file = request.FILES.get('file')

    # 1. Validate File Upload
    if not file:
        return Response({"error": "No file uploaded."}, status=status.HTTP_400_BAD_REQUEST)

    if not (file.name.endswith('.xls') or file.name.endswith('.xlsx')):
        return Response({"error": "Invalid file type. Please upload an Excel sheet (.xls, .xlsx)."}, status=status.HTTP_400_BAD_REQUEST)

    # 2. Fetch or Create Required 'Computer' AssetCategory
    computer_category = AssetCategory.objects.filter(name_en__iexact="Computer").first()
    if not computer_category:
        computer_category = AssetCategory.objects.filter(id=8).first()
    if not computer_category:
        computer_category, _ = AssetCategory.objects.get_or_create(
            name_en="Computer",
            defaults={"name_ar": "حواسب وآلات حاسبة", "category_type": "base_asset", "code": "PC"}
        )

    try:
        # Read file skipping 4 header rows according to structure (data starts at Excel row 5 / index 4)
        df = pd.read_excel(file, sheet_name=0, header=None, skiprows=4, dtype=str)

        success_logs = []
        error_logs = []
        processed_serials_in_file = set()

        for index, row in df.iterrows():
            row_number = index + 5  # Offsets skipped headers and zero-based index

            # ------------------------------------------------------------------
            # STEP A: Extract raw row strings based on exact Excel column layout
            # ------------------------------------------------------------------
            branch_name = clean_val(row, 0)   # Col A: Branch
            sector_name = clean_val(row, 1)   # Col B: Sector
            dept_name   = clean_val(row, 2)   # Col C: Dept.
            emp_code    = clean_val(row, 3)   # Col D: Code
            emp_name    = clean_val(row, 4)   # Col E: Name

            laptop_flag  = clean_val(row, 6)  # Col G: Laptop
            desktop_flag = clean_val(row, 8)  # Col I: Desktop
            pc_type = "Laptop" if laptop_flag else ("Desktop" if desktop_flag else "Laptop")

            brand            = clean_val(row, 10)             # Col K: Brand
            model            = clean_val(row, 11)             # Col L: Model / PN
            raw_receipt_date = clean_val(row, 13)             # Col N: Receipt Date -> assignment_date
            receipt_date     = parse_date(raw_receipt_date) if raw_receipt_date else None
            serial_num       = clean_val(row, 14)             # Col O: Serial Number
            processor        = clean_val(row, 15)             # Col P: Processor
            memory           = clean_val(row, 16)             # Col Q: Memory
            hard_disk        = clean_val(row, 17)             # Col R: Hard Disk

            mon_brand   = clean_val(row, 19)                  # Col T: Screen Brand
            mon_model   = clean_val(row, 20)                  # Col U: Screen Model / PN
            mon_inches  = clean_val(row, 21)                  # Col V: Screen Inches
            mon_serial  = clean_val(row, 22)                  # Col W: Screen SN

            kb_brand    = clean_val(row, 25)                  # Col Z: Keyboard Brand
            kb_model    = clean_val(row, 26)                  # Col AA: Keyboard Model / PN
            kb_serial   = clean_val(row, 27)                  # Col AB: Keyboard SN

            ms_brand    = clean_val(row, 29)                  # Col AD: Mouse Brand
            ms_model    = clean_val(row, 30)                  # Col AE: Mouse Model / PN
            ms_serial   = clean_val(row, 31)                  # Col AF: Mouse SN

            bag_brand          = clean_val(row, 33)           # Col AH: Carry Case Brand
            bag_desc           = clean_val(row, 34)           # Col AI: Carry Case Model / PN
            accessories_others = clean_val(row, 36)           # Col AK: Accessories / Others

            # ------------------------------------------------------------------
            # STEP B: Skip empty trailing rows & validate required fields
            # ------------------------------------------------------------------
            if not serial_num and not any([branch_name, sector_name, dept_name, emp_code, brand, model]):
                continue

            if not serial_num:
                error_logs.append(f"Row {row_number}: Skipped - Serial Number is missing.")
                continue

            if not emp_code or not str(emp_code).strip():
                error_logs.append(f"Row {row_number}: Skipped - no emp_code.")
                continue

            if serial_num in processed_serials_in_file:
                error_logs.append(f"Row {row_number}: Skipped - Duplicate Serial Number '{serial_num}' found multiple times in this file.")
                continue

            processed_serials_in_file.add(serial_num)

            # ------------------------------------------------------------------
            # STEP C: Database Execution inside isolated atomic block
            # ------------------------------------------------------------------
            try:
                with transaction.atomic():
                    # 1. Database Duplicate Check
                    existing_base_asset = BaseAsset.objects.filter(serial_number=serial_num).first()
                    computer = None

                    if existing_base_asset:
                        if existing_base_asset.status == 'assigned':
                            error_logs.append(f"Row {row_number}: Skipped - Asset '{serial_num}' is already assigned to an employee.")
                            continue
                        elif existing_base_asset.status in ['maintenance', 'scrapped']:
                            status_display = existing_base_asset.get_status_display()
                            error_logs.append(f"Row {row_number}: Skipped - Asset '{serial_num}' cannot be assigned (Status: {status_display}).")
                            continue

                        try:
                            computer = existing_base_asset.computerasset
                        except ComputerAsset.DoesNotExist:
                            error_logs.append(f"Row {row_number}: Skipped - Serial '{serial_num}' exists under a non-computer category.")
                            continue

                    # 2. Smart Organization Lookups using find_matching_object
                    branch = (
                        find_matching_object(Branch, "name_ar", branch_name)
                        or find_matching_object(Branch, "name_en", branch_name)
                    )
                    if not branch:
                        error_logs.append(f"Row {row_number}: Skipped - Branch '{branch_name}' does not exist.")
                        continue

                    sector = find_matching_object(Sector, "sector_name", sector_name)
                    if not sector:
                        error_logs.append(f"Row {row_number}: Skipped - Sector '{sector_name}' does not exist.")
                        continue

                    department = find_matching_object(Department, "name", dept_name)
                    if not department:
                        error_logs.append(f"Row {row_number}: Skipped - Department '{dept_name}' does not exist.")
                        continue

                    branch_struct, _ = BranchStructure.objects.get_or_create(
                        branch=branch,
                        sector=sector,
                        department=department
                    )

                    # 3. Employee Lookup (emp_code is guaranteed to exist)
                    lookup_code = str(emp_code).strip()
                    employee, _ = Employee.objects.get_or_create(
                        employee_code=lookup_code,
                        defaults={
                            'name_ar': emp_name or lookup_code,
                            'branch_structure': branch_struct
                        }
                    )

                    # 4. Create or Update Computer Asset
                    if computer:
                        computer.brand = brand or computer.brand
                        computer.model_or_pn = model or computer.model_or_pn
                        computer.pc_type = pc_type or computer.pc_type
                        computer.processor = processor or computer.processor
                        computer.memory_ram = memory or computer.memory_ram
                        computer.hard_disk = hard_disk or computer.hard_disk

                        computer.monitor_brand = mon_brand
                        computer.monitor_model = mon_model
                        computer.monitor_inches = mon_inches
                        computer.monitor_serial = mon_serial

                        computer.keyboard_brand = kb_brand
                        computer.keyboard_model = kb_model
                        computer.keyboard_serial = kb_serial

                        computer.mouse_brand = ms_brand
                        computer.mouse_model = ms_model
                        computer.mouse_serial = ms_serial

                        computer.bag_brand = bag_brand
                        computer.bag_model_or_description = bag_desc
                        computer.accessories_others = accessories_others

                        if not computer.created_at:
                            computer.created_at = timezone.now()

                        computer.save()
                    else:
                        new_asset_code = get_next_asset_code()
                        computer = ComputerAsset.objects.create(
                            asset_code=new_asset_code,
                            category=computer_category,
                            pc_type=pc_type,
                            serial_number=serial_num,
                            brand=brand or "Generic",
                            model_or_pn=model or "",
                            processor=processor,
                            memory_ram=memory,
                            hard_disk=hard_disk,
                            status='in_stock',
                            created_at=timezone.now(),
                            monitor_brand=mon_brand,
                            monitor_model=mon_model,
                            monitor_inches=mon_inches,
                            monitor_serial=mon_serial,
                            keyboard_brand=kb_brand,
                            keyboard_model=kb_model,
                            keyboard_serial=kb_serial,
                            mouse_brand=ms_brand,
                            mouse_model=ms_model,
                            mouse_serial=ms_serial,
                            bag_brand=bag_brand,
                            bag_model_or_description=bag_desc,
                            accessories_others=accessories_others
                        )

                    # 5. Assign Custody to Employee (if receipt_date is empty, keep assignment_date=None)
                    assign_date = receipt_date if receipt_date else None

                    ConsumerCustody.objects.create(
                        asset=computer,
                        employee=employee,
                        branch_structure=None,
                        action_type='issue',
                        assignment_date=assign_date,
                        assigned_by=request.user if request.user.is_authenticated else None,
                        notes="Bulk imported and assigned via Excel"
                    )

                    computer.status = 'assigned'
                    if not computer.created_at:
                        computer.created_at = timezone.now()
                    computer.save()

                    date_display = assign_date if assign_date else "-"
                    success_logs.append(
                        f"Row {row_number}: Successfully assigned Computer '{serial_num}' to Employee '{employee.employee_code}' (Date: {date_display})."
                    )

            except Exception as row_error:
                error_logs.append(f"Row {row_number}: Skipped due to error - {str(row_error)}")
                continue

        return Response({
            "message": "File processing completed.",
            "success_count": len(success_logs),
            "error_count": len(error_logs),
            "success_logs": success_logs,
            "error_logs": error_logs
        }, status=status.HTTP_200_OK)

    except Exception as e:
        return Response({"error": f"Failed to process file: {str(e)}"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


import re
import pandas as pd
from django.db import transaction
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.organization.models import Branch, Sector, Department, BranchStructure
from apps.custody.models import Employee


def _normalize_header(name):
    if name is None or pd.isna(name):
        return ""
    s = str(name).strip().lower()
    s = re.sub(r"[^a-z0-9]+", "_", s).strip("_")
    return s


def _find_column(columns_map, aliases):
    """Finds the actual DataFrame column name by matching normalized header spelling."""
    for alias in aliases:
        norm_alias = _normalize_header(alias)
        if norm_alias in columns_map:
            return columns_map[norm_alias]
    for norm_col, orig_col in columns_map.items():
        for alias in aliases:
            norm_alias = _normalize_header(alias)
            if norm_alias and (norm_col == norm_alias or norm_col.startswith(norm_alias + "_") or norm_col.endswith("_" + norm_alias)):
                return orig_col
    return None


def _cell_str(val):
    if val is None or pd.isna(val):
        return None
    if isinstance(val, float) and val.is_integer():
        val = int(val)
    s = str(val).strip()
    if s.endswith(".0") and s[:-2].isdigit():
        s = s[:-2]
    return s if s and s.lower() != "nan" else None


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def import_employees_from_excel(request):
    """
    Bulk-import multiple employees from an Excel file using header spelling
    (not fixed column index numbers). Requires employee_code, name_ar, branch,
    sector, and department. Ignores date columns.
    """
    if not request.user.has_perm("custody.add_employee"):
        return Response(
            {"error": "You do not have permission to register employees."},
            status=status.HTTP_403_FORBIDDEN,
        )

    file = request.FILES.get("file")
    if not file:
        return Response({"error": "No file uploaded."}, status=status.HTTP_400_BAD_REQUEST)

    if not (file.name.lower().endswith(".xlsx") or file.name.lower().endswith(".xls")):
        return Response(
            {"error": "Invalid file type. Please upload an Excel file (.xlsx or .xls)."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    try:
        df = pd.read_excel(file, sheet_name=0, dtype=str)
        if df.empty:
            return Response({"error": "The uploaded Excel sheet has no rows."}, status=status.HTTP_400_BAD_REQUEST)

        # Map normalized header spelling -> original column header (ignores unnamed/empty headers)
        columns_map = {}
        for col in df.columns:
            norm = _normalize_header(col)
            if norm and not norm.startswith("unnamed"):
                columns_map[norm] = col

        col_code = _find_column(columns_map, ["employee_code", "emp_code", "employee_id", "code"])
        col_name_ar = _find_column(columns_map, ["name_ar", "arabic_name", "employee_name_ar", "name"])
        col_name_en = _find_column(columns_map, ["name_en", "english_name", "employee_name_en"])
        col_email = _find_column(columns_map, ["email", "email_address", "mail"])
        col_branch = _find_column(columns_map, ["branch", "branch_name", "location"])
        col_sector = _find_column(columns_map, ["sector", "sector_name"])
        col_dept = _find_column(columns_map, ["department", "dept", "department_name"])

        missing_headers = [
            label
            for label, found in [
                ("employee_code", col_code),
                ("name_ar", col_name_ar),
                ("branch", col_branch),
                ("sector", col_sector),
                ("department", col_dept),
            ]
            if not found
        ]
        if missing_headers:
            return Response(
                {"error": f"Missing required column header(s): {', '.join(missing_headers)}."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        success_logs = []
        error_logs = []
        seen_codes = set()

        for idx, row in df.iterrows():
            row_num = idx + 2  # +1 for 0-index, +1 for header row

            emp_code = _cell_str(row[col_code])
            name_ar = _cell_str(row[col_name_ar])
            branch_val = _cell_str(row[col_branch])
            sector_val = _cell_str(row[col_sector])
            dept_val = _cell_str(row[col_dept])

            name_en = _cell_str(row[col_name_en]) if col_name_en else ""
            email = _cell_str(row[col_email]) if col_email else None

            # Skip completely empty rows
            if not any([emp_code, name_ar, branch_val, sector_val, dept_val, name_en, email]):
                continue

            # Validate all 5 required fields
            missing_fields = [
                field
                for field, val in [
                    ("employee_code", emp_code),
                    ("name_ar", name_ar),
                    ("branch", branch_val),
                    ("sector", sector_val),
                    ("department", dept_val),
                ]
                if not val
            ]
            if missing_fields:
                error_logs.append(
                    f"Row {row_num}: Skipped - Missing required field(s): {', '.join(missing_fields)}."
                )
                continue

            if emp_code in seen_codes:
                error_logs.append(
                    f"Row {row_num}: Skipped - Duplicate employee_code '{emp_code}' in file."
                )
                continue
            seen_codes.add(emp_code)

            try:
                with transaction.atomic():
                    if Employee.objects.filter(employee_code=emp_code).exists():
                        error_logs.append(
                            f"Row {row_num}: Skipped - Employee with code '{emp_code}' already exists."
                        )
                        continue

                    branch = (
                        find_matching_object(Branch, "name_en", branch_val)
                        or find_matching_object(Branch, "name_ar", branch_val)
                    )
                    if not branch:
                        error_logs.append(
                            f"Row {row_num}: Skipped - Branch '{branch_val}' not found."
                        )
                        continue

                    sector = find_matching_object(Sector, "sector_name", sector_val)
                    if not sector:
                        error_logs.append(
                            f"Row {row_num}: Skipped - Sector '{sector_val}' not found."
                        )
                        continue

                    department = find_matching_object(Department, "name", dept_val)
                    if not department:
                        error_logs.append(
                            f"Row {row_num}: Skipped - Department '{dept_val}' not found."
                        )
                        continue

                    structure_obj, _ = BranchStructure.objects.get_or_create(
                        branch=branch,
                        sector=sector,
                        department=department,
                    )

                    Employee.objects.create(
                        employee_code=emp_code,
                        name_ar=name_ar,
                        name_en=name_en or "",
                        email=email,
                        branch_structure=structure_obj,
                    )

                    success_logs.append(
                        f"Row {row_num}: Added employee '{emp_code}' ({name_ar})."
                    )

            except Exception as row_err:
                error_logs.append(f"Row {row_num}: Skipped due to error - {str(row_err)}")

        return Response(
            {
                "message": "Employee import completed.",
                "success_count": len(success_logs),
                "error_count": len(error_logs),
                "success_logs": success_logs,
                "error_logs": error_logs,
            },
            status=status.HTTP_200_OK,
        )

    except Exception as e:
        return Response(
            {"error": f"Failed to process file: {str(e)}"},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )