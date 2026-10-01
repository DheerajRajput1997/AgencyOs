# C:\Users\dharminder.singh\Documents\AgencyOS\core\tests\test_hierarchy_rbac.py

from django_tenants.test.cases import TenantTestCase
from django_tenants.utils import tenant_context
from django.contrib.auth.models import User
from django.db.models import Q
from django.core.exceptions import PermissionDenied

from employees.models import Employee
from clients.models import Project, Client as AgencyClient
from management.models import UserModulePermission
from attendance.utils import get_manageable_employees
from billing.views import get_accessible_projects, get_billing_access_level

class AgencyOSHierarchicalRBACTest(TenantTestCase):
    
    @classmethod
    def setup_tenant(cls, tenant):
        """Mock the core.Client Tenant Model for the test schema."""
        tenant.name = "Test Agency Subdomain"
        tenant.schema_name = "test_schema"
        return tenant

    @classmethod
    def setup_domain(cls, domain):
        """Mock the core.Domain URL for the test schema."""
        domain.domain = "test.agencyos.localhost"
        domain.is_primary = True
        return domain

    def setUp(self):
        super().setUp() # Initializes the Tenant Schema routing
        
        """
        Simulate the exact 101-person company structure.
        CEO -> Manager 1 -> TL A (7 Execs) & TL B (7 Execs)
        CEO -> Manager 2 (No Execs for control testing)
        """
        with tenant_context(self.tenant):
            
            # 1. Create CEO (Superuser)
            self.user_ceo = User.objects.create_superuser(username='ceo', email='ceo@agencyos.com', password='password')
            self.emp_ceo = Employee.objects.create(
                user=self.user_ceo, first_name='Chief', last_name='Executive', employee_id='CEO-01', email='ceo@agencyos.com'
            )

            # 2. Create Managers
            self.user_mgr1 = User.objects.create_user(username='mgr1', email='mgr1@agencyos.com', password='password')
            self.emp_mgr1 = Employee.objects.create(
                user=self.user_mgr1, first_name='Manager', last_name='One', manager=self.emp_ceo, employee_id='MGR-01', email='mgr1@agencyos.com'
            )
            
            self.user_mgr2 = User.objects.create_user(username='mgr2', email='mgr2@agencyos.com', password='password')
            self.emp_mgr2 = Employee.objects.create(
                user=self.user_mgr2, first_name='Manager', last_name='Two', manager=self.emp_ceo, employee_id='MGR-02', email='mgr2@agencyos.com'
            )

            # 3. Create Team Leads under Manager 1
            self.user_tl_a = User.objects.create_user(username='tl_a', email='tla@agencyos.com', password='password')
            self.emp_tl_a = Employee.objects.create(
                user=self.user_tl_a, first_name='TL', last_name='Alpha', manager=self.emp_mgr1, employee_id='TL-A', email='tla@agencyos.com'
            )

            self.user_tl_b = User.objects.create_user(username='tl_b', email='tlb@agencyos.com', password='password')
            self.emp_tl_b = Employee.objects.create(
                user=self.user_tl_b, first_name='TL', last_name='Beta', manager=self.emp_mgr1, employee_id='TL-B', email='tlb@agencyos.com'
            )

            # 4. Create 7 Executives under TL A
            self.execs_a = []
            for i in range(1, 8):
                u = User.objects.create_user(username=f'exec_a_{i}', email=f'exec_a_{i}@agencyos.com', password='password')
                e = Employee.objects.create(
                    user=u, first_name=f'ExecA', last_name=str(i), manager=self.emp_tl_a, employee_id=f'EX-A-{i}', email=f'exec_a_{i}@agencyos.com'
                )
                self.execs_a.append(e)

            # 5. Create 7 Executives under TL B
            self.execs_b = []
            for i in range(1, 8):
                u = User.objects.create_user(username=f'exec_b_{i}', email=f'exec_b_{i}@agencyos.com', password='password')
                e = Employee.objects.create(
                    user=u, first_name=f'ExecB', last_name=str(i), manager=self.emp_tl_b, employee_id=f'EX-B-{i}', email=f'exec_b_{i}@agencyos.com'
                )
                self.execs_b.append(e)
                
            # 6. Setup Dummy Projects & Customer for Billing/Client Isolation Tests
            self.dummy_client = AgencyClient.objects.create(company_name="Acme Corp")
            
            # 🛡️ SECURITY FIX: Added unique sow_number
            self.project_mgr1 = Project.objects.create(
                client=self.dummy_client, project_name="Mgr 1 Master Project", internal_poc=self.emp_mgr1, start_date='2025-01-01', sow_number="SOW-MGR1-001"
            )
            self.project_tl_a = Project.objects.create(
                client=self.dummy_client, project_name="TL A Local Project", internal_poc=self.emp_tl_a, start_date='2025-01-01', sow_number="SOW-TLA-001"
            )

    def test_matrix_gatekeeper_lockout(self):
        """
        TEST: If an executive has NO matrix permissions, they are locked out.
        """
        with tenant_context(self.tenant):
            exec_user = self.execs_a[0].user
            
            # Test Billing Module Gatekeeper
            access_level = get_billing_access_level(exec_user)
            self.assertEqual(access_level, 'none', "User should have 'none' access if not explicitly granted in the Matrix.")

    def test_tl_visibility_boundary(self):
        """
        TEST: TL A can only see themselves + their 7 executives. (Total 8).
        They MUST NOT see TL B, Manager 1, or Execs under TL B.
        """
        with tenant_context(self.tenant):
            # Grant Matrix Permission for Attendance
            UserModulePermission.objects.create(user=self.user_tl_a, module_name='attendance_approvals', access_level='edit')
            
            manageable_team = get_manageable_employees(self.user_tl_a)
            
            # TL A (1) + 7 Execs = 8
            self.assertEqual(manageable_team.count(), 8, "TL A is seeing data outside of their direct hierarchy.")
            self.assertIn(self.emp_tl_a, manageable_team, "TL A should see themselves.")
            self.assertIn(self.execs_a[0], manageable_team, "TL A should see their direct reports.")
            self.assertNotIn(self.execs_b[0], manageable_team, "SECURITY FAILURE: TL A can see TL B's executive.")
            self.assertNotIn(self.emp_mgr1, manageable_team, "SECURITY FAILURE: TL A can see their Manager.")

    def test_manager_visibility_boundary(self):
        """
        TEST: Manager 1 sees themselves, TL A, TL B, and all 14 Executives. (Total 17).
        They MUST NOT see Manager 2 or CEO.
        """
        with tenant_context(self.tenant):
            # Grant Matrix Permission for Attendance
            UserModulePermission.objects.create(user=self.user_mgr1, module_name='attendance_approvals', access_level='edit')
            
            manageable_team = get_manageable_employees(self.user_mgr1)
            
            # Mgr (1) + TLs (2) + Execs (14) = 17
            self.assertEqual(manageable_team.count(), 17, "Manager 1's span of control is calculating incorrectly.")
            self.assertIn(self.emp_mgr1, manageable_team)
            self.assertIn(self.emp_tl_a, manageable_team)
            self.assertIn(self.execs_b[5], manageable_team, "Manager 1 must see indirect subordinates.")
            
            self.assertNotIn(self.emp_mgr2, manageable_team, "SECURITY FAILURE: Manager 1 can see Manager 2.")
            self.assertNotIn(self.emp_ceo, manageable_team, "SECURITY FAILURE: Manager 1 can see the CEO.")

    def test_manager_cross_contamination(self):
        """
        TEST: Manager 2 has NO subordinates. Should only see themselves (Total 1).
        """
        with tenant_context(self.tenant):
            UserModulePermission.objects.create(user=self.user_mgr2, module_name='attendance_approvals', access_level='edit')
            manageable_team = get_manageable_employees(self.user_mgr2)
            
            self.assertEqual(manageable_team.count(), 1)
            self.assertEqual(manageable_team.first(), self.emp_mgr2)

    def test_project_rls_isolation(self):
        """
        TEST: Standard employees (with 'view' billing access) only see projects assigned to them.
        """
        with tenant_context(self.tenant):
            # Grant 'view' Matrix Permission for Billing
            UserModulePermission.objects.create(user=self.user_tl_a, module_name='billing', access_level='view')
            
            accessible_projects = get_accessible_projects(self.user_tl_a)
            
            self.assertEqual(accessible_projects.count(), 1, "TL A should only see 1 project.")
            self.assertEqual(accessible_projects.first(), self.project_tl_a)
            self.assertNotIn(self.project_mgr1, accessible_projects, "SECURITY FAILURE: TL A can see Manager 1's project.")

    def test_ceo_global_visibility(self):
        """
        TEST: Superuser/CEO sees absolutely everything.
        """
        with tenant_context(self.tenant):
            # Superuser doesn't strictly need a UserModulePermission entry, the helper overrides it.
            manageable_team = get_manageable_employees(self.user_ceo)
            
            # CEO (1) + Mgrs (2) + TLs (2) + Execs (14) = 19 Total Employees
            self.assertEqual(manageable_team.count(), 19, "CEO is missing global visibility.")
            
            # CEO sees all projects
            accessible_projects = get_accessible_projects(self.user_ceo)
            self.assertEqual(accessible_projects.count(), 2, "CEO should see all projects.")