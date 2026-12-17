import {BrowserRouter, Navigate, Route, Routes} from 'react-router-dom'
import {QueryClient, QueryClientProvider} from '@tanstack/react-query'
import {AuthProvider} from './contexts/AuthContext'
import {AppLayout} from './components/layout/AppLayout'
import {LoginPage} from './pages/LoginPage'
import {DashboardPage} from './pages/DashboardPage'
import {AnfragenDashboard} from './pages/anfragen/AnfragenDashboard'
import {AnfrageWorkspace} from './pages/anfragen/AnfrageWorkspace'
import {UeberblickTab} from './pages/anfragen/tabs/UeberblickTab'
import {OrganisationTab} from './pages/anfragen/tabs/OrganisationTab'
import {SuchprofilTab} from './pages/anfragen/tabs/SuchprofilTab'
import {IdeeTab} from './pages/anfragen/tabs/IdeeTab'
import {MatchingTab} from './pages/anfragen/tabs/MatchingTab'
import {AnfrageNeu} from './pages/anfragen/AnfrageNeu'
import {AnfrageEdit} from './pages/anfragen/AnfrageEdit'
import {OrganisationenListe} from './pages/organisationen/OrganisationenListe'
import {OrganisationDetail} from './pages/organisationen/OrganisationDetail'
import {OrganisationForm} from './pages/organisationen/OrganisationForm'
import {OrganisationEdit} from './pages/organisationen/OrganisationEdit'
import {SuchprofileListe} from './pages/suchprofile/SuchprofileListe'
import {SuchprofilDetail} from './pages/suchprofile/SuchprofilDetail'
import {SuchprofilForm} from './pages/suchprofile/SuchprofilForm'
import {SuchprofilEdit} from './pages/suchprofile/SuchprofilEdit'
import {FoerderprogrammeListe} from './pages/foerderprogramme/FoerderprogrammeListe'
import {FoerderprogrammDetail} from './pages/foerderprogramme/FoerderprogrammDetail'
import {FoerderprogrammForm} from './pages/foerderprogramme/FoerderprogrammForm'
import {FoerderprogrammEdit} from './pages/foerderprogramme/FoerderprogrammEdit'
import {MatchingPage} from './pages/matching/MatchingPage'
import {EignungspruefungPage} from './pages/eignungspruefung/EignungspruefungPage'

// QueryClient: Caching-Schicht für API-Requests
// Vergleich Java: wie Spring Cache, aber für den Browser
const queryClient = new QueryClient({
    defaultOptions: {
        queries: {
            staleTime: 1000 * 60,  // Daten 1 Minute als frisch betrachten
            retry: 1,
        },
    },
})

export default function App() {
    return (
        <QueryClientProvider client={queryClient}>
            <AuthProvider>
                <BrowserRouter>
                    <Routes>
                        {/* Öffentliche Route */}
                        <Route path="/login" element={<LoginPage/>}/>

                        {/* Geschützte Routen — AppLayout prüft Auth */}
                        <Route element={<AppLayout/>}>
                            <Route index element={<DashboardPage/>}/>
                            <Route path="/anfragen" element={<AnfragenDashboard/>}/>
                            <Route path="/anfragen/neu" element={<AnfrageNeu/>}/>
                            {/* Fall-Workspace (F-02): Anfrage-Detail mit Prozess-Tabs */}
                            <Route path="/anfragen/:id" element={<AnfrageWorkspace/>}>
                                <Route index element={<UeberblickTab/>}/>
                                <Route path="organisation" element={<OrganisationTab/>}/>
                                <Route path="suchprofil" element={<SuchprofilTab/>}/>
                                <Route path="idee" element={<IdeeTab/>}/>
                                <Route path="matching" element={<MatchingTab/>}/>
                                <Route path="eignung" element={<EignungspruefungPage/>}/>
                            </Route>
                            <Route path="/anfragen/:id/bearbeiten" element={<AnfrageEdit/>}/>
                            <Route path="/organisationen" element={<OrganisationenListe/>}/>
                            <Route path="/organisationen/neu" element={<OrganisationForm/>}/>
                            <Route path="/organisationen/:id" element={<OrganisationDetail/>}/>
                            <Route path="/organisationen/:id/bearbeiten" element={<OrganisationEdit/>}/>
                            <Route path="/suchprofile" element={<SuchprofileListe/>}/>
                            <Route path="/suchprofile/neu" element={<SuchprofilForm/>}/>
                            <Route path="/suchprofile/:id" element={<SuchprofilDetail/>}/>
                            <Route path="/suchprofile/:id/bearbeiten" element={<SuchprofilEdit/>}/>
                            <Route path="/foerderprogramme" element={<FoerderprogrammeListe/>}/>
                            <Route path="/foerderprogramme/neu" element={<FoerderprogrammForm/>}/>
                            <Route path="/foerderprogramme/:id" element={<FoerderprogrammDetail/>}/>
                            <Route path="/foerderprogramme/:id/bearbeiten" element={<FoerderprogrammEdit/>}/>
                            <Route path="/matching" element={<MatchingPage/>}/>
                        </Route>

                        {/* Fallback */}
                        <Route path="*" element={<Navigate to="/" replace/>}/>
                    </Routes>
                </BrowserRouter>
            </AuthProvider>
        </QueryClientProvider>
    )
}
