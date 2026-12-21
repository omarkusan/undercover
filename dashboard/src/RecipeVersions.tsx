import type { RecipeVersion } from "./api";
import { Diff } from "./Diff";
import { dateTime, words } from "./format";
import { Chip } from "./StatusChip";

/** The improver's recipe, newest version first, each opening to its diff. */
export function RecipeVersions({
  recipes,
}: Readonly<{ recipes: RecipeVersion[] }>) {
  return (
    <section className="panel" aria-labelledby="recipes">
      <h2 id="recipes">The improver's recipe</h2>
      <p className="muted">
        The steps the improver follows in each round. Its last step proposes a
        better recipe, which a senior handler approves or rejects.
      </p>
      <ul className="recipe-versions">
        {recipes.map((recipe) => (
          <li key={recipe.number}>
            <details open={recipe.current}>
              <summary>
                <span className="mono">Recipe version {recipe.number}</span>{" "}
                {recipe.current && <Chip tone="green">Current</Chip>}{" "}
                <span className="muted">
                  {recipe.approved_by
                    ? `approved by ${recipe.approved_by}`
                    : `from ${recipe.proposed_by}`}
                  , {dateTime(recipe.created_at)}
                </span>
              </summary>
              <p className="prose">{words(recipe.reason)}</p>
              {recipe.diff.length ? (
                <Diff
                  lines={recipe.diff}
                  label={`Changes in recipe version ${String(recipe.number)}`}
                />
              ) : (
                <pre className="instructions">{recipe.recipe}</pre>
              )}
            </details>
          </li>
        ))}
      </ul>
    </section>
  );
}
