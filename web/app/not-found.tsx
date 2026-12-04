import Link from "next/link";

export default function NotFound() {
  return (
    <main className="notice">
      <h1>This incident does not exist.</h1>
      <p>
        The link may be incomplete. <Link href="/">Open the latest incident</Link>
      </p>
    </main>
  );
}
