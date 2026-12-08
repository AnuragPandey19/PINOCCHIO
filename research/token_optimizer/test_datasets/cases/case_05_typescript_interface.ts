export interface UserAccount<T = string> {
    id: T;
    username: string;
    roles: Array<string>;
    isActive: boolean;
}

export class AuthorizationGuard {
    static checkAccess(user: UserAccount, requiredRole: string): boolean {
        if (!user.isActive) {
            throw new Error('Account suspended');
        }
        return user.roles.includes(requiredRole);
    }
}
