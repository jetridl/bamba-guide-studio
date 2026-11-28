import { Navigate, createBrowserRouter } from "react-router"

import { GuideEditorPage } from "@/features/editor/GuideEditorPage"
import { GuideListPage } from "@/features/guides/GuideListPage"
import { ImportGuidePage } from "@/features/guides/ImportGuidePage"
import { JourneyEditorPage } from "@/features/journeys/JourneyEditorPage"
import { JourneyListPage } from "@/features/journeys/JourneyListPage"
import { ImportReviewPage } from "@/features/reviews/ImportReviewPage"
import { NewGuidePage } from "@/features/guides/NewGuidePage"
import { ActivityPage } from "@/features/people/ActivityPage"
import { UsersPage } from "@/features/people/UsersPage"
import { RequireRole } from "@/features/people/RequireRole"

export const router = createBrowserRouter([
  {
    path: "/",
    element: <Navigate replace to="/guides" />,
  },
  {
    path: "/guides",
    element: <GuideListPage />,
  },
  {
    path: "/guides/new",
    element: <NewGuidePage />,
  },
  {
    // Only a publisher brings in files; everyone else starts guides in the Studio.
    path: "/guides/import",
    element: (
      <RequireRole role="publisher">
        <ImportGuidePage />
      </RequireRole>
    ),
  },
  {
    path: "/guides/:guideId/reviews/import",
    element: (
      <RequireRole role="publisher">
        <ImportReviewPage />
      </RequireRole>
    ),
  },
  {
    path: "/activity",
    element: <ActivityPage />,
  },
  {
    path: "/users",
    element: (
      <RequireRole role="admin">
        <UsersPage />
      </RequireRole>
    ),
  },
  {
    // One route for the guide and its pages, so moving between them never
    // remounts the editor and never drops an unsaved edit.
    path: "/guides/:guideId/*",
    element: <GuideEditorPage />,
  },
  {
    path: "/journeys",
    element: <JourneyListPage />,
  },
  {
    path: "/journeys/:journeyId",
    element: <JourneyEditorPage />,
  },
])
