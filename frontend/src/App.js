import React from 'react';
import { Routes, Route } from 'react-router-dom';
import ProtectedRoute, { RequirePermission } from './components/common/ProtectedRoute';
import Sidebar from './components/common/Sidebar';
import AppBar from './components/common/AppBar';
import ComingSoonPage from './pages/ComingSoonPage';
import { usePermissions } from './services/permissions';
import TeamPage from './pages/TeamPage';
import LandingPage from './pages/LandingPage';
import LoginPage from './pages/LoginPage';
import RegisterPage from './pages/RegisterPage';
import DashboardPage from './pages/DashboardPage';
import NewHCPPage from './pages/NewHCPPage';
import HCPDetailPage from './pages/HCPDetailPage';
import KOLDetailPage from './pages/KOLDetailPage';
import AssessmentPage from './pages/AssessmentPage';
import ResultsPage from './pages/ResultsPage';
import AccountPage from './pages/AccountPage';
import AssessmentsListPage from './pages/AssessmentsListPage';
import CheckoutPage from './pages/CheckoutPage';
import PublicFormPage from './pages/PublicFormPage';
import SurveysPage from './pages/SurveysPage';
import SurveyEditPage from './pages/SurveyEditPage';
import SurveyResultsPage from './pages/SurveyResultsPage';
import PublicSurveyPage from './pages/PublicSurveyPage';
import PublicPollPage from './pages/PublicPollPage';
import PollPresentPage from './pages/PollPresentPage';
import PollJoinPage from './pages/PollJoinPage';
import OfficePollAddin from './pages/OfficePollAddin';
import OfficePollTaskpane from './pages/OfficePollTaskpane';
import PublicMeetingJoinPage from './pages/PublicMeetingJoinPage';
import PublicClientPortalPage from './pages/PublicClientPortalPage';
import PollingPage from './pages/PollingPage';
import LivePollsPage from './pages/LivePollsPage';
import LivePollWorkspace from './pages/LivePollWorkspace';
import AdvisoryBoardsPage from './pages/AdvisoryBoardsPage';
import MeetingRoomPage from './pages/MeetingRoomPage';
import DoctorPortalPage from './pages/DoctorPortalPage';
import ResetPasswordPage from './pages/ResetPasswordPage';

const COLLAPSE_KEY = 'turaquant-sidebar-collapsed';

function AuthenticatedLayout({ children }) {
  // The shell owns the chrome state so the app bar and the sidebar stay in sync
  // — the collapse control sits in the bar, the thing it collapses does not.
  const [collapsed, setCollapsed] = React.useState(() => {
    try { return localStorage.getItem(COLLAPSE_KEY) === '1'; } catch (e) { return false; }
  });
  const [drawerOpen, setDrawerOpen] = React.useState(false);
  const { me } = usePermissions();
  const userName = me?.full_name || me?.email || 'User';
  const isPlatformAdmin = me?.role === 'super_admin' || me?.role === 'admin';
  // granted ∩ selected, worked out by the API; null = everything.
  const allowedServices = !isPlatformAdmin && Array.isArray(me?.effective_services) ? me.effective_services : null;

  const toggleCollapse = React.useCallback(() => {
    setCollapsed((prev) => {
      const next = !prev;
      try { localStorage.setItem(COLLAPSE_KEY, next ? '1' : '0'); } catch (e) { /* ignore */ }
      return next;
    });
  }, []);

  const closeDrawer = React.useCallback(() => setDrawerOpen(false), []);

  return (
    <div className={`app-shell${collapsed ? ' sidebar-collapsed' : ''}`}>
      <Sidebar
        collapsed={collapsed}
        drawerOpen={drawerOpen}
        onCloseDrawer={closeDrawer}
        allowedServices={allowedServices}
      />
      <div className="app-main">
        <AppBar
          collapsed={collapsed}
          onToggleCollapse={toggleCollapse}
          onOpenDrawer={() => setDrawerOpen(true)}
          userName={userName}
        />
        <div className="app-content">{children}</div>
      </div>
    </div>
  );
}

function ProtectedPage({ children, perm, orgAdmin }) {
  return (
    <ProtectedRoute>
      <AuthenticatedLayout>
        <RequirePermission perm={perm} orgAdmin={orgAdmin}>{children}</RequirePermission>
      </AuthenticatedLayout>
    </ProtectedRoute>
  );
}

export default function App() {
  return (
    <Routes>
      {/* Public routes */}
      <Route path="/" element={<LandingPage />} />
      <Route path="/login" element={<LoginPage />} />
      <Route path="/reset-password" element={<ResetPasswordPage />} />
      {/* A doctor's own area; it has its own session, apart from the team's */}
      <Route path="/doctor" element={<DoctorPortalPage />} />
      <Route path="/register" element={<RegisterPage />} />
      <Route path="/form/:token" element={<PublicFormPage />} />
      <Route path="/survey/:token" element={<PublicSurveyPage />} />
      <Route path="/poll/:token" element={<PublicPollPage />} />
      {/* Live poll presenting (Slido-style): audience join, presenter screen, PowerPoint add-in */}
      <Route path="/join" element={<PollJoinPage />} />
      <Route path="/join/:code" element={<PollJoinPage />} />
      <Route path="/present/:key" element={<PollPresentPage />} />
      <Route path="/office/poll" element={<OfficePollAddin />} />
      <Route path="/office/taskpane" element={<OfficePollTaskpane />} />
      <Route path="/meeting/join/:token" element={<PublicMeetingJoinPage />} />
      <Route path="/client/:token" element={<PublicClientPortalPage />} />

      {/* Protected routes */}
      <Route path="/dashboard" element={<ProtectedPage><DashboardPage /></ProtectedPage>} />
      <Route path="/advisory-boards" element={<ProtectedPage perm="advisory_boards.view"><AdvisoryBoardsPage /></ProtectedPage>} />
      {/* Full-screen meeting room — no navbar/layout chrome */}
      <Route path="/meeting-room/:meetingId" element={<ProtectedRoute><RequirePermission perm="advisory_boards.host"><MeetingRoomPage /></RequirePermission></ProtectedRoute>} />
      <Route path="/assessments" element={<ProtectedPage perm="kol_database.view conferences.view assessments.view assessment_forms.view find_kols.view"><AssessmentsListPage /></ProtectedPage>} />
      <Route path="/surveys" element={<ProtectedPage perm="surveys.view"><SurveysPage /></ProtectedPage>} />
      <Route path="/surveys/:id/edit" element={<ProtectedPage perm="surveys.edit"><SurveyEditPage /></ProtectedPage>} />
      <Route path="/surveys/:id/results" element={<ProtectedPage perm="surveys.view"><SurveyResultsPage /></ProtectedPage>} />
      <Route path="/polling" element={<ProtectedPage perm="polling.view"><PollingPage /></ProtectedPage>} />
      <Route path="/live-polls" element={<ProtectedPage perm="polling.view"><LivePollsPage /></ProtectedPage>} />
      <Route path="/live-polls/:id" element={<ProtectedPage perm="polling.edit"><LivePollWorkspace /></ProtectedPage>} />
      <Route path="/hcp/new" element={<ProtectedPage perm="assessments.create"><NewHCPPage /></ProtectedPage>} />
      {/* Same form in re-assessment mode: the record exists, so the fields
          arrive pre-filled and saving updates instead of creating. */}
      <Route path="/hcp/:id/reassess" element={<ProtectedPage perm="assessments.edit"><NewHCPPage /></ProtectedPage>} />
      <Route path="/hcp/:id" element={<ProtectedPage perm="assessments.view"><HCPDetailPage /></ProtectedPage>} />
      <Route path="/kols/:id" element={<ProtectedPage perm="find_kols.view"><KOLDetailPage /></ProtectedPage>} />
      <Route path="/hcp/:id/assess" element={<ProtectedPage perm="assessments.create assessments.edit"><AssessmentPage /></ProtectedPage>} />
      <Route path="/hcp/:id/results" element={<ProtectedPage perm="assessments.view"><ResultsPage /></ProtectedPage>} />
      <Route path="/account" element={<ProtectedPage><AccountPage /></ProtectedPage>} />
      <Route path="/team" element={<ProtectedPage orgAdmin><TeamPage /></ProtectedPage>} />
      {/* Granted but not yet built — a real page beats a 404. */}
      <Route path="/publications" element={<ProtectedPage perm="publications.view"><ComingSoonPage module="publications" /></ProtectedPage>} />
      <Route path="/consensus" element={<ProtectedPage perm="consensus.view"><ComingSoonPage module="consensus" /></ProtectedPage>} />
      <Route path="/recent-guidelines" element={<ProtectedPage perm="recent_guidelines.view"><ComingSoonPage module="recent_guidelines" /></ProtectedPage>} />
      <Route path="/checkout" element={<ProtectedPage perm="billing.edit"><CheckoutPage /></ProtectedPage>} />
    </Routes>
  );
}
